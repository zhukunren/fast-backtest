from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from backtest.reporting.diagnostics import build_backtest_single_run_report
from backtest.result import CurvePayload, RunResult

from .diagnostics.multi_start import MultiStartRerunDiagnosticsService, SessionRunner
from .runtime import RuntimeContext


def build_diagnostic_snapshot(report: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(report, dict):
        return {}
    concentration = report.get("concentration") or {}
    multi_start = report.get("multi_start") or {}
    capacity = report.get("capacity") or {}
    exposure = capacity.get("exposure") if isinstance(capacity, dict) else {}
    exposure = exposure if isinstance(exposure, dict) else {}
    issues = report.get("issues") or []
    return {
        "issue_count": int(len(issues)),
        "issue_types": [
            str(item.get("issue_type"))
            for item in issues
            if isinstance(item, dict) and str(item.get("issue_type") or "").strip()
        ],
        "feedback_lines": [str(item) for item in report.get("feedback_lines") or [] if str(item).strip()],
        "top1_slot_profit_share": concentration.get("top1_slot_profit_share"),
        "trade_return_hhi": concentration.get("trade_return_hhi"),
        "avg_trade_return": concentration.get("avg_trade_return"),
        "stock_equal_avg_trade_return": concentration.get("stock_equal_avg_trade_return"),
        "robust_score": multi_start.get("robust_score") if isinstance(multi_start, dict) else None,
        "oos_gap": multi_start.get("oos_gap") if isinstance(multi_start, dict) else None,
        "worst_cum_return": multi_start.get("worst_cum_return") if isinstance(multi_start, dict) else None,
        "p95_participation_rate": capacity.get("p95_participation_rate") if isinstance(capacity, dict) else None,
        "impact_cost_bps_estimate": capacity.get("impact_cost_bps_estimate") if isinstance(capacity, dict) else None,
        "max_single_name_weight": exposure.get("max_single_name_weight"),
        "max_gross_exposure": exposure.get("max_gross_exposure"),
    }


def diagnostic_output_path(ctx: RuntimeContext) -> Path:
    return ctx.run_meta_dir / f"{ctx.run_id}_diagnostics.json"


def write_diagnostic_report(
    *, ctx: RuntimeContext, report: dict[str, Any], ensure_meta: Callable[[], dict[str, Any]] | None = None
) -> Path:
    out_path = diagnostic_output_path(ctx)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    ctx.diagnostic_report = report
    ctx.diagnostic_path = out_path

    meta = ctx.meta or (ensure_meta() if ensure_meta is not None else {})
    artifacts = meta.setdefault("artifacts", {})
    artifacts["diagnostics_path"] = str(out_path)
    meta["diagnostics"] = build_diagnostic_snapshot(report)
    ctx.meta = meta
    return out_path


class BacktestDiagnosticsService:
    """回测结束后的诊断总服务，编排单次诊断与多起始点复跑诊断。"""

    def __init__(self, *, session_runner: SessionRunner | None = None) -> None:
        self.multi_start = MultiStartRerunDiagnosticsService(session_runner=session_runner)

    @staticmethod
    def diagnostic_output_path(ctx: RuntimeContext) -> Path:
        return diagnostic_output_path(ctx)

    @staticmethod
    def build_diagnostic_snapshot(report: dict[str, Any] | None) -> dict[str, Any]:
        return build_diagnostic_snapshot(report)

    def collect_and_write(
        self, ctx: RuntimeContext, result: RunResult | None, *, ensure_meta: Callable[[], dict[str, Any]] | None = None
    ) -> None:
        diagnostics_cfg = getattr(ctx.cfg, "diagnostics", None)
        if not bool(getattr(diagnostics_cfg, "enabled", True)):
            return

        try:
            if not isinstance(result, RunResult) or not isinstance(result.payload, CurvePayload):
                return
            merged_df = result.payload.equity_curve
            if merged_df is None:
                return
            report = build_backtest_single_run_report(result=result)
            if not isinstance(report, dict):
                return
            report = self.multi_start.maybe_attach(report, merged_df=merged_df, ctx=ctx)
            write_diagnostic_report(ctx=ctx, report=report, ensure_meta=ensure_meta)
        except Exception as exc:
            ctx.logger.warning("diagnostics_build_failed run_id=%s error=%s", ctx.run_id, exc)


__all__ = ["BacktestDiagnosticsService", "MultiStartRerunDiagnosticsService"]
