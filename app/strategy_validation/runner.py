from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Mapping

from config import AppConfig, apply_config_overrides

from ..backtest_session_service import BacktestSessionOutcome
from ..diagnostics.snapshot import build_diagnostic_snapshot
from ..session_metadata import read_session_meta_reason
from .common import ensure_dict, slugify
from .models import StrategyValidationCase, StrategyValidationProtocol

ValidationSession = Callable[..., BacktestSessionOutcome]


def default_output_root(cfg: AppConfig, *, run_id: str, module: str) -> Path:
    module_slug = slugify(str(module).split(".")[-1])
    return Path(cfg.paths.repo_root) / "output" / "tools" / "strategy_validation" / f"{run_id}_{module_slug}"


def _case_path_overrides(case_root: Path) -> dict[str, Any]:
    return {
        "paths.signal_data": case_root / "signal_data",
        "paths.stock_data": case_root / "stock_data",
        "paths.trade_data": case_root / "trade_data",
        "paths.return_date": case_root / "return_date",
        "paths.return_date_with_returns": case_root / "return_date_with_returns",
        "paths.net_value_unique_date": case_root / "net_value_unique_date",
    }


def _result_payload(result: Any) -> dict[str, Any]:
    if result is None:
        return {}
    final_net_value = getattr(result, "final_net_value", None)
    max_drawdown = getattr(result, "max_drawdown", None)
    return {
        "final_net_value": float(final_net_value) if final_net_value is not None else None,
        "cum_return": (float(final_net_value) - 1.0) if final_net_value is not None else None,
        "max_drawdown": float(max_drawdown) if max_drawdown is not None else None,
        "signal_stock_count": int(getattr(result, "signal_stock_count", 0) or 0),
        "actual_segment_trade_count": int(getattr(result, "actual_segment_trade_count", 0) or 0),
        "actual_segment_avg_trade_return": float(getattr(result, "actual_segment_avg_trade_return", 0.0) or 0.0),
        "actual_segment_win_rate": float(getattr(result, "actual_segment_win_rate", 0.0) or 0.0),
        "duration_sec": float(getattr(result, "duration_sec", 0.0) or 0.0),
    }


def _serialize_mapping(mapping: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in mapping.items():
        out[str(key)] = str(value) if isinstance(value, Path) else value
    return out


def run_validation_case(
    *,
    session: ValidationSession,
    base_cfg: AppConfig,
    module: str,
    protocol: StrategyValidationProtocol,
    case: StrategyValidationCase,
    root_dir: Path,
) -> dict[str, Any]:
    case_root = root_dir / "cases" / case.name
    defaults_overrides = ensure_dict(protocol.defaults.get("overrides"), label="protocol.defaults.overrides")
    merged_overrides = dict(defaults_overrides)
    merged_overrides.update(case.overrides)
    merged_overrides.update(_case_path_overrides(case_root))
    merged_overrides["strategy.module"] = module
    if case.start_time:
        merged_overrides["backtest.start_time"] = case.start_time
    if case.end_time:
        merged_overrides["backtest.end_time"] = case.end_time
    cfg = apply_config_overrides(base_cfg, merged_overrides)

    outcome = session(
        cfg,
        raw_print=lambda *args, **kwargs: None,
        print_summary=False,
        stock_code_list=case.stock_code_list,
    )
    run_meta_path = outcome.ctx.run_meta_dir / f"{outcome.ctx.run_id}.json"
    diagnostic_path = outcome.ctx.diagnostic_path
    meta: dict[str, Any] = {}
    if run_meta_path.exists():
        loaded = json.loads(run_meta_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            meta = loaded
    elif isinstance(outcome.ctx.meta, dict):
        meta = dict(outcome.ctx.meta)

    diagnostics_report = outcome.ctx.diagnostic_report if isinstance(outcome.ctx.diagnostic_report, dict) else {}
    diagnostics_snapshot = build_diagnostic_snapshot(diagnostics_report)
    error_reason = ""
    if outcome.result is None:
        error_reason = read_session_meta_reason(meta, default="backtest_session_failed")

    return {
        "name": case.name,
        "description": case.description,
        "gate_required": bool(case.gate_required),
        "status": "completed" if outcome.result is not None else "failed",
        "error": error_reason,
        "window": {
            "start_time": cfg.backtest.start_time,
            "end_time": cfg.backtest.end_time,
        },
        "overrides": _serialize_mapping(merged_overrides),
        "stock_code_list": list(case.stock_code_list or ()),
        "result": _result_payload(outcome.result),
        "diagnostics": diagnostics_report,
        "diagnostics_snapshot": diagnostics_snapshot,
        "artifacts": {
            "case_root": str(case_root),
            "run_id": outcome.ctx.run_id,
            "log_path": str(outcome.ctx.tag_log_path),
            "run_meta_path": str(run_meta_path) if run_meta_path.exists() else "",
            "diagnostics_path": str(diagnostic_path) if diagnostic_path is not None else "",
        },
        "meta": meta,
    }


__all__ = ["default_output_root", "run_validation_case"]
