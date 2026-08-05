"""
Read backtest output data for all strategy directories.

Strategy list is anchored to .py files in builtin/generated/custom/validated.
For each strategy, the latest completed run (if any) is looked up from run_meta.
"""
from __future__ import annotations

import ast
import json
import math
from pathlib import Path
from typing import Any

from web.api_request_support import build_aligned_curve_payload


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _get_output_root() -> Path:
    return _project_root() / "output"


def _strategy_dirs() -> list[tuple[str, Path]]:
    """Return (module_prefix, directory) for all strategy directories."""
    root = _project_root()
    return [
        ("strategy_library.builtin", root / "strategy_library" / "builtin"),
        ("strategy_library.generated", root / "strategy_library" / "generated"),
        ("strategy_library.custom", root / "strategy_library" / "custom"),
        ("strategy_library.validated", root / "strategy_library" / "validated"),
    ]


def _web_data_root() -> Path:
    return Path(__file__).resolve().parent / "data"


def _strategy_key(module: str) -> str:
    """Normalize module path for comparison."""
    return module.replace("/", ".").replace("\\", ".").strip(".").lower()


def _short_name(module: str) -> str:
    return module.rsplit(".", 1)[-1] if "." in module else module


def _find_stem_fallback_run_data(
    run_index: dict[str, dict[str, Any]],
    stem: str,
) -> dict[str, Any] | None:
    suffix = "." + stem.casefold()
    best_data: dict[str, Any] | None = None
    best_run_id = ""

    for key in sorted(run_index.keys(), key=str.casefold):
        if not key.endswith(suffix):
            continue
        candidate = run_index[key]
        run_id = str(candidate.get("run_id", "") or "")
        if best_data is None or run_id > best_run_id:
            best_data = candidate
            best_run_id = run_id

    return best_data


# ---------------------------------------------------------------------------
# Extract strategy dict metadata from .py file without importing it
# ---------------------------------------------------------------------------

def _extract_dict_from_file(path: Path, name: str) -> dict[str, Any]:
    """
    Parse a strategy dict from a strategy .py file using AST.
    Handles both module-level NAME = {...} and class Strategy: NAME = {...}.
    """
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except Exception:
        return {}

    for node in ast.walk(tree):
        # Module-level: NAME = {...}
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return _eval_dict_node(node.value)
        # Class-level: class Strategy: NAME = {...}
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.Assign):
                    for target in item.targets:
                        if isinstance(target, ast.Name) and target.id == name:
                            return _eval_dict_node(item.value)
    return {}


def _extract_meta_from_file(path: Path) -> dict[str, Any]:
    """Parse STRATEGY_META from a strategy .py file."""
    return _extract_dict_from_file(path, "STRATEGY_META")


def _extract_semantics_from_file(path: Path) -> dict[str, Any]:
    """Parse STRATEGY_SEMANTICS from a strategy .py file."""
    return _extract_dict_from_file(path, "STRATEGY_SEMANTICS")


def _extract_description_from_file(path: Path) -> dict[str, Any]:
    """Parse STRATEGY_DESCRIPTION from a strategy .py file."""
    return _extract_dict_from_file(path, "STRATEGY_DESCRIPTION")


def _extract_limits_from_file(path: Path) -> dict[str, Any]:
    """Parse STRATEGY_LIMITS from a strategy .py file."""
    return _extract_dict_from_file(path, "STRATEGY_LIMITS")


def _eval_dict_node(node: ast.AST) -> dict[str, Any]:
    """Safely evaluate an AST node that should be a dict literal."""
    try:
        value = ast.literal_eval(node)
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


# ---------------------------------------------------------------------------
# Build run_meta index (module -> latest completed run)
# ---------------------------------------------------------------------------

def _build_run_index(output_root: Path) -> dict[str, dict[str, Any]]:
    """
    Scan run_meta/*.json once, return {strategy_key: best_run_data}.
    """
    meta_dir = output_root / "run_meta"
    if not meta_dir.is_dir():
        return {}

    best: dict[str, dict[str, Any]] = {}
    for f in sorted(meta_dir.glob("*.json"), key=lambda p: p.name.casefold()):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue

        if data.get("extra", {}).get("status") != "completed":
            continue
        module = data.get("strategy_module", "")
        if not module:
            continue

        key = _strategy_key(module)
        run_id = data.get("run_id", f.stem)

        prev = best.get(key)
        if prev is not None and prev.get("run_id", "") >= run_id:
            continue
        best[key] = data

    return best


# ---------------------------------------------------------------------------
# Strategy list
# ---------------------------------------------------------------------------

_SKIP_STEMS = {"__init__", "common", "offline_smoke", "guardrails"}


def _normalize_drawdown_metric(value: Any) -> Any:
    """Keep legacy list/detail responses on the positive drawdown contract."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    return abs(number) if math.isfinite(number) else value


def list_strategies(output_root: Path | None = None) -> list[dict[str, Any]]:
    """
    Scan all strategy directories (builtin/generated/custom/validated).
    Each entry enriched with latest completed run results (if any).
    Strategies with results sorted first (by return desc), then unrun ones.
    """
    root = output_root or _get_output_root()
    run_index = _build_run_index(root)

    strategies: list[dict[str, Any]] = []

    for prefix, directory in _strategy_dirs():
        if not directory.is_dir():
            continue
        group = prefix.split(".")[-1] if "." in prefix else prefix

        for py_file in sorted(directory.glob("*.py"), key=lambda p: p.name.casefold()):
            stem = py_file.stem
            if stem.startswith("_") or stem in _SKIP_STEMS:
                continue

            module = f"{prefix}.{stem}"
            meta = _extract_meta_from_file(py_file)
            semantics = _extract_semantics_from_file(py_file)
            description = _extract_description_from_file(py_file)
            limits = _extract_limits_from_file(py_file)

            top_n = meta.get("top_n", meta.get("portfolio_num_j", "?"))
            pj = meta.get("portfolio_num_j", "?")
            pi = meta.get("portfolio_num_i", "?")

            entry: dict[str, Any] = {
                "strategy_module": module,
                "strategy_key": _strategy_key(module),
                "short_name": stem,
                "file": py_file.name,
                "group": group,
                "top_n": top_n,
                "portfolio": f"{pj}x{pi}",
                "strategy_semantics": semantics,
                "strategy_description": description,
                "strategy_limits": limits,
                "strategy_type": semantics.get("strategy_type"),
                "holding_period": semantics.get("holding_period"),
                "market": semantics.get("market"),
                "timeframe": semantics.get("timeframe"),
                "entry": description.get("entry"),
                "exit": description.get("exit"),
                "ranking": description.get("ranking"),
                "has_result": False,
                "run_id": None,
                "timestamp": None,
                "start_time": None,
                "end_time": None,
                "duration_sec": None,
                "cum_return": None,
                "max_drawdown": None,
                "final_net_value": None,
                "trade_count": None,
                "avg_trade_return": None,
                "win_rate": None,
            }

            run_data = run_index.get(_strategy_key(module))
            if run_data is None:
                run_data = _find_stem_fallback_run_data(run_index, stem)

            if run_data is not None:
                result = run_data.get("result", {})
                backtest = run_data.get("backtest", {})
                entry.update({
                    "has_result": True,
                    "run_id": run_data.get("run_id"),
                    "timestamp": run_data.get("timestamp"),
                    "start_time": backtest.get("start_time", ""),
                    "end_time": backtest.get("end_time", ""),
                    "duration_sec": run_data.get("duration_sec", 0),
                    "cum_return": result.get("cum_return"),
                    "max_drawdown": _normalize_drawdown_metric(result.get("max_drawdown")),
                    "final_net_value": result.get("final_net_value"),
                    "trade_count": result.get("actual_segment_trade_count"),
                    "avg_trade_return": result.get("actual_segment_avg_trade_return"),
                    "win_rate": result.get("actual_segment_win_rate"),
                })

            strategies.append(entry)

    strategies.sort(key=lambda s: (
        0 if s["has_result"] else 1,
        -(s["cum_return"] or 0) if s["has_result"] else 0,
        s["short_name"],
    ))
    return strategies


# ---------------------------------------------------------------------------
# Strategy detail / net_value / trades
# ---------------------------------------------------------------------------

def _latest_run_id(module: str, output_root: Path) -> str | None:
    """Find the latest completed run_id matching a module (exact or stem)."""
    run_index = _build_run_index(output_root)
    key = _strategy_key(module)
    stem = _short_name(module).lower()

    data = run_index.get(key)
    if data is None:
        data = _find_stem_fallback_run_data(run_index, stem)
    if data is None:
        return None
    return data.get("run_id")


def get_strategy_detail(module: str, output_root: Path | None = None) -> dict[str, Any] | None:
    root = output_root or _get_output_root()
    run_id = _latest_run_id(module, root)
    if run_id is None:
        return None
    meta_path = root / "run_meta" / f"{run_id}.json"
    if not meta_path.is_file():
        return None
    try:
        detail = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(detail, dict):
        return None
    if "max_drawdown" in detail:
        detail["max_drawdown"] = _normalize_drawdown_metric(detail.get("max_drawdown"))
    result = detail.get("result")
    if isinstance(result, dict) and "max_drawdown" in result:
        detail["result"] = {
            **result,
            "max_drawdown": _normalize_drawdown_metric(result.get("max_drawdown")),
        }
    return detail


def get_strategy_net_value(module: str, output_root: Path | None = None) -> dict[str, Any] | None:
    root = output_root or _get_output_root()
    run_id = _latest_run_id(module, root)
    if run_id is None:
        return None

    nv_path = _web_data_root() / run_id / "net_value.json"
    if nv_path.is_file():
        try:
            return json.loads(nv_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    csv_path = root / "net_value_unique_date" / "merged_net_value_with_sum.csv"
    if csv_path.is_file():
        return _parse_net_value_csv(csv_path)

    return None


def get_strategy_trades(module: str, output_root: Path | None = None) -> dict[str, Any] | None:
    root = output_root or _get_output_root()
    run_id = _latest_run_id(module, root)
    if run_id is None:
        return None

    trades_path = _web_data_root() / run_id / "trades.json"
    if trades_path.is_file():
        try:
            return json.loads(trades_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    csv_path = root / "net_value_unique_date" / "trade_segments_summary.csv"
    if csv_path.is_file():
        return _parse_trades_csv(csv_path)

    return None


def get_strategy_daily_holdings(module: str, output_root: Path | None = None) -> dict[str, Any] | None:
    root = output_root or _get_output_root()
    run_id = _latest_run_id(module, root)
    if run_id is None:
        return None

    holdings_path = _web_data_root() / run_id / "daily_holdings.json"
    if holdings_path.is_file():
        try:
            payload = json.loads(holdings_path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        if not isinstance(payload.get("dates"), list):
            return None
        if not isinstance(payload.get("holdings_by_date"), dict):
            return None
        if not isinstance(payload.get("summary_by_date"), dict):
            return None
        return payload
    return None


# ---------------------------------------------------------------------------
# Multi-strategy comparison
# ---------------------------------------------------------------------------

def get_compare_net_values(
    modules: list[str], output_root: Path | None = None
) -> dict[str, Any] | None:
    payloads: list[tuple[str, dict[str, Any]]] = []
    for module in modules:
        nv = get_strategy_net_value(module, output_root)
        if not isinstance(nv, dict):
            continue
        name = _short_name(module)
        payloads.append((name, nv))
    return build_aligned_curve_payload(payloads)


# ---------------------------------------------------------------------------
# CSV parsing helpers
# ---------------------------------------------------------------------------

def _parse_net_value_csv(path: Path) -> dict[str, Any] | None:
    try:
        import pandas as pd

        df = pd.read_csv(path)
        if df.empty or "trade_date" not in df.columns:
            return None

        df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d")
        data: dict[str, Any] = {"dates": df["trade_date"].tolist()}

        if "sum_net_value" in df.columns:
            nv = pd.to_numeric(df["sum_net_value"], errors="coerce").fillna(1.0)
            data["net_value"] = [round(float(v), 6) for v in nv]
            peak = nv.cummax().clip(lower=1.0)
            dd = (nv - peak) / peak
            data["drawdown"] = [round(float(v), 6) for v in dd]

        if "utilization_rate" in df.columns:
            util = pd.to_numeric(df["utilization_rate"], errors="coerce").fillna(0.0)
            data["utilization"] = [round(float(v), 4) for v in util]

        return data
    except Exception:
        return None


def _parse_trades_csv(path: Path) -> dict[str, Any] | None:
    try:
        import pandas as pd

        df = pd.read_csv(path, encoding="utf-8-sig")
        if df.empty:
            return None
        return {"columns": list(df.columns), "records": df.to_dict(orient="records")}
    except Exception:
        return None
