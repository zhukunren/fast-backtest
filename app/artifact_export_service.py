from __future__ import annotations

import time
from typing import Any

from backtest.run_result import PortfolioRunResult
from core.run_metadata import build_run_metadata, write_run_metadata

from .runtime import RuntimeContext


class ArtifactExportService:
    """Handle run metadata writes and best-effort artifact exports."""

    def write_running_metadata(self, ctx: RuntimeContext, *, strategy_meta) -> dict[str, Any]:
        meta = build_run_metadata(
            ctx.cfg,
            run_id=ctx.run_id,
            start_time=ctx.cfg.backtest.start_time,
            end_time=ctx.cfg.backtest.end_time,
            fast_pipeline=ctx.cfg.run.fast_pipeline,
            strategy_module=ctx.cfg.strategy.module,
            strategy_meta=strategy_meta,
            execution_policy=ctx.execution_policy,
            risk_cfg=ctx.risk_cfg,
            extra={"status": "running"},
        )
        write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
        return meta

    def write_failure_metadata(self, ctx: RuntimeContext, *, reason: str) -> dict[str, Any]:
        meta = ctx.meta or self.write_running_metadata(ctx, strategy_meta=None)
        meta["extra"]["status"] = "failed"
        meta["extra"]["reason"] = reason
        meta["duration_sec"] = float(time.time() - ctx.start_ts)
        write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
        return meta

    def write_completed_metadata(
        self,
        ctx: RuntimeContext,
        *,
        result: PortfolioRunResult | None = None,
    ) -> None:
        meta = ctx.meta or self.write_running_metadata(ctx, strategy_meta=None)
        meta["duration_sec"] = float(time.time() - ctx.start_ts)
        meta["extra"]["status"] = "completed"
        write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
        ctx.logger.info("run_complete run_id=%s duration=%.2f", ctx.run_id, meta["duration_sec"])
        self.export_web_data(ctx, result=result)

    @staticmethod
    def export_web_data(
        ctx: RuntimeContext,
        *,
        result: PortfolioRunResult | None = None,
    ) -> None:
        """Export run data to web dashboard (best-effort, never fails the run)."""
        try:
            from web.exporter import export_run

            export_run(
                ctx.run_id,
                artifacts=result.artifacts if isinstance(result, PortfolioRunResult) else None,
                store=ctx.store if result is None else None,
            )
        except Exception:
            pass
