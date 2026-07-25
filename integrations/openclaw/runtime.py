from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import sys
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd

from integrations.deprecated_compatibility import with_deprecation_metadata

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if TYPE_CHECKING:
    from backtest.result import RunResult

TEMPLATE_PATHS = {
    "basic": ROOT / "strategies" / "templates" / "template.py",
}
GENERATED_DIR = ROOT / "strategy_library" / "generated"
DEFAULT_PROTOCOL_PATH = ROOT / "docs" / "validation" / "strategy_validation_protocol_template.json"


def _load_validation_deps() -> tuple[Callable[..., Any], type[Any]]:
    from app.strategy_validation_service import StrategyValidationService
    from config import get_config

    return get_config, StrategyValidationService


def _load_backtest_deps() -> tuple[Callable[..., Any], Callable[..., Any], Callable[..., Any], Callable[..., Any]]:
    from app.backtest_session_service import run_backtest_session_with_overrides
    from app.session_metadata import read_session_meta_reason, read_session_meta_status
    from config import get_config

    return get_config, run_backtest_session_with_overrides, read_session_meta_reason, read_session_meta_status


@contextlib.contextmanager
def _suppress_console_noise():
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        yield


def slugify_strategy_name(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_]+", "_", str(name or "").strip())
    slug = re.sub(r"_+", "_", slug).strip("_").lower()
    if not slug:
        raise ValueError("strategy_name must contain at least one ASCII letter or digit")
    return slug


def build_generated_module_name(strategy_name: str) -> str:
    slug = slugify_strategy_name(strategy_name)
    return f"strategy_library.generated.openclaw_{slug}"


def module_to_path(module_name: str) -> Path:
    module_name = str(module_name or "").strip()
    if not module_name:
        raise ValueError("module_name is required")
    if module_name.endswith(".py") or "/" in module_name or "\\" in module_name:
        path = Path(module_name)
        return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()
    return (ROOT / Path(*module_name.split("."))).with_suffix(".py")


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "item") and callable(getattr(value, "item")):
        try:
            return value.item()
        except Exception:
            return str(value)
    return value


def dataframe_preview(df: pd.DataFrame | None, *, limit: int = 5) -> list[dict[str, Any]]:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return []
    preview = df.head(limit).copy()
    for column in preview.columns:
        series = preview[column]
        if pd.api.types.is_datetime64_any_dtype(series):
            preview[column] = series.dt.strftime("%Y-%m-%d")
    return _json_safe(preview.to_dict(orient="records"))


def build_health_report() -> dict[str, Any]:
    templates = [
        {
            "name": name,
            "path": path.relative_to(ROOT).as_posix(),
            "exists": path.exists(),
        }
        for name, path in sorted(TEMPLATE_PATHS.items())
    ]
    return {
        "ok": True,
        "adapter": "openclaw",
        "repo_root": str(ROOT),
        "generated_dir": str(GENERATED_DIR),
        "default_protocol": str(DEFAULT_PROTOCOL_PATH),
        "templates": templates,
    }


def scaffold_strategy_module(
    strategy_name: str,
    *,
    template_name: str = "basic",
    overwrite: bool = False,
) -> dict[str, Any]:
    template_path = TEMPLATE_PATHS.get(str(template_name or "basic").strip().lower())
    if template_path is None:
        supported = ", ".join(sorted(TEMPLATE_PATHS))
        raise ValueError(f"unsupported template_name: {template_name!r}; expected one of: {supported}")
    if not template_path.exists():
        raise FileNotFoundError(f"template not found: {template_path}")

    module_name = build_generated_module_name(strategy_name)
    target_path = module_to_path(module_name)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    existed = target_path.exists()
    if existed and not overwrite:
        action = "reused"
    else:
        shutil.copyfile(template_path, target_path)
        action = "overwritten" if existed else "created"

    return {
        "ok": True,
        "action": action,
        "strategy_name": strategy_name,
        "module": module_name,
        "path": str(target_path),
        "template": str(template_name),
    }


def run_validation(
    module_name: str,
    *,
    protocol_path: str | Path | None = None,
    output_root: str | Path | None = None,
) -> dict[str, Any]:
    get_config, StrategyValidationService = _load_validation_deps()
    cfg = get_config(reload=True)
    service = StrategyValidationService()
    protocol = service.load_protocol(protocol_path or DEFAULT_PROTOCOL_PATH)
    with _suppress_console_noise():
        report = service.run(
            base_cfg=cfg,
            module=str(module_name).strip(),
            protocol=protocol,
            output_root=output_root,
        )
    summary = report.get("summary") or {}
    raw_output_root = str(report.get("output_root") or "").strip()
    output_dir = Path(raw_output_root) if raw_output_root else None
    return {
        "ok": bool(summary.get("passed")),
        "module": str(module_name).strip(),
        "decision": summary.get("decision"),
        "output_root": str(output_dir) if output_dir is not None else "",
        "json_report": str(output_dir / "validation_report.json") if output_dir is not None else "",
        "markdown_report": str(output_dir / "validation_report.md") if output_dir is not None else "",
        "summary": _json_safe(summary),
        "preflight": _json_safe(report.get("preflight") or {}),
        "identity": _json_safe(report.get("identity") or {}),
        "research_governance": _json_safe(report.get("research_governance") or {}),
    }


def _collect_run_artifacts(result: RunResult) -> dict[str, Any]:
    from backtest.decisions import SignalDecisionArtifacts
    from backtest.result import AssessPayload, CurvePayload

    payload = result.payload
    net_value_df = payload.equity_curve if isinstance(payload, CurvePayload) else None
    summary_df = payload.summary_df if isinstance(payload, AssessPayload) else None
    if isinstance(payload, CurvePayload) and isinstance(payload.decision_artifacts, SignalDecisionArtifacts):
        summary_df = payload.decision_artifacts.backtest_summary_df
    metrics = payload.metrics if isinstance(payload, CurvePayload) else None
    trade_date_start = None
    trade_date_end = None
    if isinstance(net_value_df, pd.DataFrame) and not net_value_df.empty and "trade_date" in net_value_df.columns:
        trade_date_start = _json_safe(pd.to_datetime(net_value_df["trade_date"].iloc[0]))
        trade_date_end = _json_safe(pd.to_datetime(net_value_df["trade_date"].iloc[-1]))

    return {
        "mode": result.request.mode,
        "final_net_value": metrics.final_net_value if metrics is not None else None,
        "max_drawdown": metrics.max_drawdown if metrics is not None else None,
        "signal_stock_count": result.request.signal_stock_count,
        "duration_sec": result.duration_sec,
        "net_value_rows": int(len(net_value_df)) if isinstance(net_value_df, pd.DataFrame) else 0,
        "trade_date_start": trade_date_start,
        "trade_date_end": trade_date_end,
        "summary_preview": dataframe_preview(summary_df),
        "net_value_preview": dataframe_preview(net_value_df),
        "stage_timings_sec": _json_safe(dict(result.timings_sec)),
    }


def run_backtest(
    module_name: str,
    *,
    start_time: str,
    end_time: str,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    (
        get_config,
        run_backtest_session_with_overrides,
        read_session_meta_reason,
        read_session_meta_status,
    ) = _load_backtest_deps()
    cfg = get_config(reload=True)
    merged_overrides: dict[str, Any] = {
        "strategy.module": str(module_name).strip(),
        "backtest.start_time": str(start_time).strip(),
        "backtest.end_time": str(end_time).strip(),
    }
    if isinstance(overrides, dict):
        merged_overrides.update(overrides)

    with _suppress_console_noise():
        outcome = run_backtest_session_with_overrides(
            cfg,
            merged_overrides,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )
    status = read_session_meta_status(outcome.ctx.meta, default="")
    reason = read_session_meta_reason(outcome.ctx.meta, default="")

    base_result = {
        "module": str(module_name).strip(),
        "start_time": str(start_time).strip(),
        "end_time": str(end_time).strip(),
        "run_id": str(outcome.ctx.run_id),
        "status": status or ("completed" if outcome.result is not None else "failed"),
        "reason": reason,
        "log_path": str(outcome.ctx.tag_log_path),
        "run_meta_dir": str(outcome.ctx.run_meta_dir),
    }
    if outcome.result is None:
        return {
            "ok": False,
            **base_result,
        }

    return {
        "ok": True,
        **base_result,
        **_collect_run_artifacts(outcome.result),
    }


def run_full_workflow(
    strategy_name: str,
    *,
    template_name: str = "basic",
    overwrite: bool = False,
    protocol_path: str | Path | None = None,
    validation_output_root: str | Path | None = None,
    start_time: str,
    end_time: str,
    backtest_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    scaffold = scaffold_strategy_module(
        strategy_name,
        template_name=template_name,
        overwrite=overwrite,
    )
    validation = run_validation(
        scaffold["module"],
        protocol_path=protocol_path,
        output_root=validation_output_root,
    )
    if not validation["ok"]:
        return {
            "ok": False,
            "module": scaffold["module"],
            "scaffold": scaffold,
            "validation": validation,
            "backtest": {
                "ok": False,
                "status": "skipped",
                "reason": "validation_failed",
            },
        }

    backtest = run_backtest(
        scaffold["module"],
        start_time=start_time,
        end_time=end_time,
        overrides=backtest_overrides,
    )
    return {
        "ok": bool(backtest.get("ok")),
        "module": scaffold["module"],
        "scaffold": scaffold,
        "validation": validation,
        "backtest": backtest,
    }


def parse_override_items(items: list[str]) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    for item in items:
        key, separator, raw_value = str(item).partition("=")
        if not separator:
            raise ValueError(f"override must use key=value form: {item!r}")
        key = key.strip()
        value_text = raw_value.strip()
        if not key:
            raise ValueError(f"override key cannot be blank: {item!r}")
        try:
            value = json.loads(value_text)
        except json.JSONDecodeError:
            lowered = value_text.lower()
            if lowered in {"true", "false"}:
                value = lowered == "true"
            else:
                value = value_text
        overrides[key] = value
    return overrides


def emit_json(payload: dict[str, Any]) -> None:
    enriched = with_deprecation_metadata(payload)
    print(json.dumps(_json_safe(enriched), ensure_ascii=True, indent=2, sort_keys=True))


__all__ = [
    "DEFAULT_PROTOCOL_PATH",
    "GENERATED_DIR",
    "ROOT",
    "TEMPLATE_PATHS",
    "build_generated_module_name",
    "build_health_report",
    "dataframe_preview",
    "emit_json",
    "module_to_path",
    "parse_override_items",
    "run_backtest",
    "run_full_workflow",
    "run_validation",
    "scaffold_strategy_module",
    "slugify_strategy_name",
]
