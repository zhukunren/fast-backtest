"""Shared support for V1/V2 acceptance and semantic-gap tools."""
from __future__ import annotations

import json
import math
import os
import re
import sys
import traceback
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from time import perf_counter
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


DEFAULT_STRATEGY = str(Path("strategies") / "generated" / "codex_chase_dd_control_breakout.py")
DEFAULT_WINDOWS: tuple[tuple[str, str], ...] = (
    ("20250301", "20250331"),
    ("20250401", "20250430"),
    ("20250501", "20250531"),
)
DEFAULT_ENGINES = ("v2", "v1")


@dataclass(frozen=True, slots=True)
class AcceptanceCase:
    strategy: str
    start_time: str
    end_time: str

    @property
    def case_id(self) -> str:
        strategy_slug = slugify(Path(self.strategy).stem or "strategy")
        return f"{strategy_slug}_{self.start_time}_{self.end_time}"


class CapturingRuntimeBootstrapService:
    """Thin wrapper that keeps the RuntimeContext available after failures."""

    def __init__(self) -> None:
        from app.runtime_bootstrap_service import RuntimeBootstrapService

        self._inner = RuntimeBootstrapService()
        self.ctx = None

    def build_runtime(self, *args, **kwargs):
        self.ctx = self._inner.build_runtime(*args, **kwargs)
        return self.ctx

    def __getattr__(self, name: str):
        return getattr(self._inner, name)


@dataclass(frozen=True, slots=True)
class SessionRun:
    record: dict[str, Any]
    outcome: Any | None = None
    exception: Exception | None = None


def slugify(raw: str) -> str:
    text = str(raw or "").strip().lower()
    text = re.sub(r"[^a-z0-9._-]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("._-")
    return text or "case"


def iso_now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    return path


def parse_windows(raw_windows: Iterable[str]) -> tuple[tuple[str, str], ...]:
    parsed: list[tuple[str, str]] = []
    for raw in raw_windows:
        text = str(raw or "").strip()
        if not text:
            continue
        if ":" in text:
            start, end = text.split(":", 1)
        elif "-" in text:
            start, end = text.split("-", 1)
        else:
            raise ValueError(f"invalid window: {raw!r}; expected YYYYMMDD:YYYYMMDD")
        start = start.strip()
        end = end.strip()
        if not (len(start) == 8 and start.isdigit() and len(end) == 8 and end.isdigit()):
            raise ValueError(f"invalid window: {raw!r}; expected YYYYMMDD:YYYYMMDD")
        if start > end:
            raise ValueError(f"invalid window: {raw!r}; start must be <= end")
        parsed.append((start, end))
    return tuple(parsed) or DEFAULT_WINDOWS


def parse_engines(raw: str) -> tuple[str, ...]:
    engines = tuple(part.strip().lower() for part in str(raw or "").split(",") if part.strip())
    invalid = [engine for engine in engines if engine not in {"v1", "v2"}]
    if invalid:
        raise ValueError(f"invalid engine(s): {invalid}; expected v1,v2")
    return engines or DEFAULT_ENGINES


def to_json_number(value: Any) -> float | int | None:
    if value is None:
        return None
    try:
        number = float(value)
    except Exception:
        return None
    if not math.isfinite(number):
        return None
    if number.is_integer():
        return int(number)
    return number


def to_float(value: Any) -> float | None:
    converted = to_json_number(value)
    if converted is None:
        return None
    return float(converted)


def json_safe(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): json_safe(raw) for key, raw in sorted(value.items(), key=lambda item: str(item[0]).casefold())}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if value is None or isinstance(value, (str, bool)):
        return value
    number = to_json_number(value)
    if number is not None:
        return number
    return str(value)


def _native_v2_run_result(result: Any) -> Any | None:
    run_result = getattr(result, "run_result", result)
    if run_result is None:
        return None
    required_attrs = ("intents", "orders", "fills", "ledger", "request")
    if all(hasattr(run_result, attr) for attr in required_attrs):
        return run_result
    return None


def _count_sequence(owner: Any, attr: str) -> int:
    value = getattr(owner, attr, ())
    if value is None:
        return 0
    try:
        return int(len(value))
    except Exception:
        return 0


def _native_v2_counts(run_result: Any) -> dict[str, int]:
    return {
        "intent_count": _count_sequence(run_result, "intents"),
        "order_count": _count_sequence(run_result, "orders"),
        "fill_count": _count_sequence(run_result, "fills"),
        "event_count": _count_sequence(run_result, "events"),
        "rejection_count": _count_sequence(run_result, "rejections"),
        "ledger_rows": _count_sequence(run_result, "ledger"),
    }


def _native_v2_universe_count(run_result: Any) -> int:
    request = getattr(run_result, "request", None)
    run_spec = getattr(request, "run_spec", None)
    universe = getattr(run_spec, "universe", ())
    if universe is None:
        return 0
    try:
        return int(len(universe))
    except Exception:
        return 0


def _native_v2_net_value_df(result: Any) -> Any:
    run_result = _native_v2_run_result(result)
    if run_result is None:
        return None
    ledger = tuple(getattr(run_result, "ledger", ()) or ())
    if not ledger:
        return None

    import pandas as pd

    request = getattr(run_result, "request", None)
    run_spec = getattr(request, "run_spec", None)
    initial_cash = float(getattr(run_spec, "initial_cash", 0.0) or 0.0)
    rows = []
    for snapshot in sorted(ledger, key=lambda item: str(getattr(item, "trade_date", ""))):
        equity = float(getattr(snapshot, "equity", 0.0) or 0.0)
        rows.append(
            {
                "trade_date": str(getattr(snapshot, "trade_date", "") or "")[:10],
                "sum_net_value": equity / initial_cash if initial_cash else 0.0,
                "equity": equity,
            }
        )
    return pd.DataFrame(rows)


def _df_last_net_value(df: Any) -> Any:
    try:
        if df is None or df.empty or "sum_net_value" not in df.columns:
            return None
        return df["sum_net_value"].iloc[-1]
    except Exception:
        return None


def result_record_from_result(result: Any, diagnostic_report: Any) -> dict[str, Any]:
    df = result.net_value_df_or_none() if hasattr(result, "net_value_df_or_none") else None
    native_run_result = _native_v2_run_result(result)
    if df is None and native_run_result is not None:
        df = _native_v2_net_value_df(result)

    trade = trade_diagnostics(diagnostic_report)
    final_net_value = getattr(result, "final_net_value", None)
    if final_net_value is None:
        final_net_value = _df_last_net_value(df)

    record = {
        "rows": df_len(df),
        "first_trade_date": df_trade_date(df, 0),
        "last_trade_date": df_trade_date(df, -1),
        "final_net_value": to_json_number(final_net_value),
        "max_drawdown": to_json_number(getattr(result, "max_drawdown", None)),
        "duration_sec": to_json_number(getattr(result, "duration_sec", None)),
        "signal_stock_count": to_json_number(getattr(result, "signal_stock_count", None)),
        "actual_segment_trade_count": to_json_number(getattr(result, "actual_segment_trade_count", None)),
        "diagnostic_trade_count": to_json_number(trade.get("trade_count")),
        "diagnostic_fill_count": to_json_number(trade.get("fill_count")),
    }
    if native_run_result is not None:
        counts = _native_v2_counts(native_run_result)
        record.update({key: to_json_number(value) for key, value in counts.items()})
        record.update(
            {
                "signal_stock_count": to_json_number(_native_v2_universe_count(native_run_result)),
                "actual_segment_trade_count": to_json_number(counts["fill_count"]),
                "diagnostic_trade_count": to_json_number(counts["fill_count"]),
                "diagnostic_fill_count": to_json_number(counts["fill_count"]),
            }
        )
    return record


def df_len(df: Any) -> int:
    return int(len(df)) if hasattr(df, "__len__") else 0


def df_trade_date(df: Any, index: int) -> str | None:
    try:
        if df is None or df.empty or "trade_date" not in df.columns:
            return None
        return str(df["trade_date"].iloc[index])[:10]
    except Exception:
        return None


def stage_diagnostics(result: Any) -> dict[str, Any]:
    artifacts = result.artifacts_or_none() if hasattr(result, "artifacts_or_none") else None
    if artifacts is not None:
        stage = artifacts.stage_or_empty()
        diagnostics = getattr(stage, "diagnostics", None)
        if not isinstance(diagnostics, Mapping):
            return {}
        out: dict[str, Any] = {}
        for key, value in sorted(diagnostics.items(), key=lambda item: str(item[0]).casefold()):
            if key == "observability":
                out[key] = value
            else:
                out[str(key)] = json_safe(value)
        return out

    native_run_result = _native_v2_run_result(result)
    if native_run_result is None:
        return {}
    diagnostics = getattr(result, "diagnostics", None)
    if not isinstance(diagnostics, Mapping):
        diagnostics = getattr(native_run_result, "diagnostics", {}) or {}

    out = {"engine": "v2"}
    if isinstance(diagnostics, Mapping):
        for key, value in sorted(diagnostics.items(), key=lambda item: str(item[0]).casefold()):
            out[str(key)] = json_safe(value)
    out.update({key: to_json_number(value) for key, value in _native_v2_counts(native_run_result).items()})
    out["signal_stock_count"] = to_json_number(_native_v2_universe_count(native_run_result))

    stage_timings = {}
    stage_timings_fn = getattr(result, "stage_timings_or_empty", None)
    if callable(stage_timings_fn):
        stage_timings = stage_timings_fn()
    if stage_timings:
        out["stage_timings_sec"] = json_safe(stage_timings)
    return out


def trade_diagnostics(report: Any) -> dict[str, Any]:
    if not isinstance(report, Mapping):
        return {}
    value = report.get("trade_diagnostics")
    return json_safe(value) if isinstance(value, Mapping) else {}


def issue_types(report: Any) -> list[str]:
    if not isinstance(report, Mapping):
        return []
    issues = report.get("issues")
    if not isinstance(issues, list):
        return []
    out = []
    for issue in issues:
        if isinstance(issue, Mapping) and issue.get("issue_type"):
            out.append(str(issue["issue_type"]))
    return sorted(set(out), key=str.casefold)


def run_overrides(
    *,
    case: AcceptanceCase,
    engine: str,
    case_root: Path,
    v2_rule_module: str = "",
) -> dict[str, Any]:
    overrides: dict[str, Any] = {
        "run.engine": engine,
        "run.run_mode": "curve",
        "run.quiet": True,
        "run.plot_net_value": False,
        "run.compute_metrics": False,
        "run.profile_timing": True,
        "run.fast_pipeline": True,
        "run.clear_outputs": True,
        "run.clear_all_tables": False,
        "run.build_topn_trade_segments_report": False,
        "diagnostics.enabled": True,
        "diagnostics.multi_start_enabled": False,
        "strategy.module": case.strategy,
        "backtest.start_time": case.start_time,
        "backtest.end_time": case.end_time,
        "paths.data_root": case_root,
        "paths.signal_data": case_root / "signal_data",
        "paths.stock_data": case_root / "stock_data",
        "paths.trade_data": case_root / "trade_data",
        "paths.return_date": case_root / "return_date",
        "paths.return_date_with_returns": case_root / "return_date_with_returns",
        "paths.net_value_unique_date": case_root / "net_value_unique_date",
    }
    if engine == "v2" and str(v2_rule_module or "").strip():
        overrides["run.v2_rule_module"] = str(v2_rule_module).strip()
    return overrides


@contextmanager
def metadata_env_scope() -> Iterable[None]:
    old_values = {
        key: os.environ.get(key)
        for key in (
            "RUN_META_LEVEL",
            "RUN_META_GIT",
            "RUN_META_DATA_MANIFEST",
            "DATA_MANIFEST_WRITE",
        )
    }
    os.environ["RUN_META_LEVEL"] = "minimal"
    os.environ["RUN_META_GIT"] = "0"
    os.environ["RUN_META_DATA_MANIFEST"] = "0"
    os.environ["DATA_MANIFEST_WRITE"] = "0"
    try:
        yield
    finally:
        for key, value in old_values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def run_case_engine(
    *,
    case: AcceptanceCase,
    engine: str,
    output_dir: Path,
    verbose: bool,
    keep_outcome: bool = False,
    v2_rule_module: str = "",
) -> SessionRun:
    from app.backtest_session_service import run_backtest_session
    from config import apply_config_overrides, config_cache_scope, get_config

    case_root = Path(output_dir) / case.case_id / engine
    base_cfg = get_config(reload=True)
    cfg = apply_config_overrides(
        base_cfg,
        run_overrides(
            case=case,
            engine=engine,
            case_root=case_root,
            v2_rule_module=v2_rule_module,
        ),
    )
    bootstrap = CapturingRuntimeBootstrapService()
    raw_print = print if verbose else (lambda *args, **kwargs: None)
    started = perf_counter()
    record: dict[str, Any] = {
        "engine": engine,
        "status": "pending",
        "strategy": case.strategy,
        "start_time": case.start_time,
        "end_time": case.end_time,
        "output_root": str(case_root),
    }
    if engine == "v2" and str(v2_rule_module or "").strip():
        record["v2_rule_module"] = str(v2_rule_module).strip()

    try:
        with metadata_env_scope(), config_cache_scope(cfg):
            outcome = run_backtest_session(
                cfg,
                raw_print=raw_print,
                print_summary=False,
                bootstrap=bootstrap,
            )
        elapsed_sec = perf_counter() - started
        ctx = outcome.ctx
        result = outcome.result
        record.update(
            {
                "run_id": ctx.run_id,
                "status": "completed" if result is not None else "no_result",
                "elapsed_sec": to_json_number(elapsed_sec),
                "run_meta_dir": str(ctx.run_meta_dir),
                "diagnostic_path": str(ctx.diagnostic_path) if ctx.diagnostic_path else None,
                "metrics": result_record_from_result(result, ctx.diagnostic_report) if result is not None else {},
                "stage_diagnostics": stage_diagnostics(result) if result is not None else {},
                "trade_diagnostics": trade_diagnostics(ctx.diagnostic_report),
                "issue_types": issue_types(ctx.diagnostic_report),
            }
        )
        return SessionRun(record=record, outcome=outcome if keep_outcome else None)
    except Exception as exc:
        elapsed_sec = perf_counter() - started
        ctx = getattr(bootstrap, "ctx", None)
        record.update(
            {
                "run_id": getattr(ctx, "run_id", None),
                "status": "failed",
                "elapsed_sec": to_json_number(elapsed_sec),
                "run_meta_dir": str(getattr(ctx, "run_meta_dir", "")) if ctx is not None else None,
                "diagnostic_path": str(getattr(ctx, "diagnostic_path", "")) if ctx is not None else None,
                "error_type": type(exc).__name__,
                "error": redact_sensitive_text(str(exc)),
                "traceback_tail": redact_sensitive_text("\n".join(traceback.format_exc().splitlines()[-40:])),
            }
        )
        return SessionRun(record=record, outcome=None, exception=exc)


def redact_sensitive_text(text: str) -> str:
    out = str(text)
    for key in (
        "MYSQL_PASSWORD",
        "TUSHARE_TOKEN",
        "TS_TOKEN",
        "QWEN_API_KEY",
        "OPENAI_API_KEY",
        "AI_API_KEY",
    ):
        value = os.environ.get(key)
        if value:
            out = out.replace(value, "<redacted>")
    out = re.sub(r"(mysql\+\w+://[^:/@\s]+:)[^@\s]+(@)", r"\1<redacted>\2", out)
    out = re.sub(r"((?:password|token|api_key)\s*[=:]\s*)[^,\s)]+", r"\1<redacted>", out, flags=re.IGNORECASE)
    return out


__all__ = [
    "AcceptanceCase",
    "DEFAULT_ENGINES",
    "DEFAULT_STRATEGY",
    "DEFAULT_WINDOWS",
    "ROOT",
    "SessionRun",
    "df_len",
    "df_trade_date",
    "iso_now",
    "issue_types",
    "json_safe",
    "parse_engines",
    "parse_windows",
    "redact_sensitive_text",
    "result_record_from_result",
    "run_case_engine",
    "stage_diagnostics",
    "to_float",
    "to_json_number",
    "trade_diagnostics",
    "write_json",
]
