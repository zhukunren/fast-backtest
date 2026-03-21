from __future__ import annotations

import json
import tempfile
from dataclasses import is_dataclass, replace
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from backtest.diagnostics import (
    attach_multi_start_to_diagnostic_report,
    build_backtest_multi_start_summary,
    build_backtest_single_run_report,
)
from backtest.portfolio_runner import run_portfolio_backtest_result
from backtest.run_result import PortfolioRunResult
from config import AppConfig
from core.global_store import clear_memory_outputs, create_store
from core.runtime_reset import reset_runtime_state

from .runtime import RuntimeContext


class SingleRunDiagnosticsService:
    """只读取本次回测显式结果，生成单次回测诊断。"""

    def build_report(
        self,
        *,
        ctx: RuntimeContext,
        result: PortfolioRunResult | pd.DataFrame | None,
    ) -> dict[str, Any] | None:
        if not isinstance(result, PortfolioRunResult):
            return None
        merged_df = result.data
        if merged_df is None or merged_df.empty or "sum_net_value" not in merged_df.columns:
            return None
        return build_backtest_single_run_report(
            merged_df=merged_df,
            artifacts=result.artifacts,
            start_time=ctx.cfg.backtest.start_time,
            end_time=ctx.cfg.backtest.end_time,
        )


class MultiStartRerunDiagnosticsService:
    """只负责多起始点窗口复跑与稳健性摘要。"""

    @staticmethod
    def build_rerun_cfg(cfg: AppConfig, *, root_dir: Path) -> AppConfig:
        if not is_dataclass(cfg) or not is_dataclass(getattr(cfg, "run", None)) or not is_dataclass(getattr(cfg, "paths", None)):
            return cfg
        return replace(
            cfg,
            run=replace(
                cfg.run,
                clear_outputs=False,
                plot_net_value=False,
                compute_metrics=False,
                fast_pipeline=True,
                build_topn_trade_segments_report=False,
                profile_timing=False,
                quiet=True,
            ),
            paths=replace(
                cfg.paths,
                data_root=root_dir,
                signal_data=root_dir / "signal_data",
                stock_data=root_dir / "stock_data",
                trade_data=root_dir / "trade_data",
                return_date=root_dir / "return_date",
                return_date_with_returns=root_dir / "return_date_with_returns",
                net_value_unique_date=root_dir / "net_value_unique_date",
            ),
        )

    def run_window_metrics(
        self,
        *,
        strategy,
        cfg: AppConfig,
        spec,
        execution_policy,
        risk_cfg,
        start_time: str,
        end_time: str,
    ) -> dict[str, float]:
        store = create_store()
        reset_runtime_state(strategy=strategy, clear_strategy_cache=False)
        clear_memory_outputs(store=store)
        result = run_portfolio_backtest_result(
            start_time,
            end_time,
            trade_func=strategy.trade_function,
            store=store,
            cfg=cfg,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            strategy=strategy,
        )
        merged_df = result.data
        if merged_df is None or merged_df.empty:
            raise RuntimeError("多起始点窗口回测结果为空")
        metrics = build_backtest_single_run_report(
            merged_df=merged_df,
            artifacts=result.artifacts,
            start_time=start_time,
            end_time=end_time,
        ).get("metrics", {})
        return metrics if isinstance(metrics, dict) else {}

    def maybe_attach(
        self,
        report: dict[str, Any],
        *,
        merged_df: pd.DataFrame,
        ctx: RuntimeContext,
        strategy,
        spec,
        execution_policy,
        risk_cfg,
    ) -> dict[str, Any]:
        diagnostics_cfg = getattr(ctx.cfg, "diagnostics", None)
        if not bool(getattr(diagnostics_cfg, "multi_start_enabled", False)):
            return report

        with tempfile.TemporaryDirectory(prefix="backtest_diag_") as tmp_dir:
            diag_cfg = self.build_rerun_cfg(ctx.cfg, root_dir=Path(tmp_dir))

            def _runner(window_start: str, window_end: str) -> dict[str, float]:
                return self.run_window_metrics(
                    strategy=strategy,
                    cfg=diag_cfg,
                    spec=spec,
                    execution_policy=execution_policy,
                    risk_cfg=risk_cfg,
                    start_time=window_start,
                    end_time=window_end,
                )

            multi_start_summary = build_backtest_multi_start_summary(
                merged_df=merged_df,
                multi_start_runner=_runner,
                multi_start_enabled=True,
                multi_start_step_days=int(getattr(diagnostics_cfg, "multi_start_step_days", 20)),
                multi_start_window_days=int(getattr(diagnostics_cfg, "multi_start_window_days", 250)),
                multi_start_max_starts=int(getattr(diagnostics_cfg, "multi_start_max_starts", 8)),
                robust_lambda=float(getattr(diagnostics_cfg, "robust_lambda", 0.5)),
                robust_gamma=float(getattr(diagnostics_cfg, "robust_gamma", 1.0)),
            )
        return attach_multi_start_to_diagnostic_report(
            report,
            multi_start_summary=multi_start_summary,
        )


class BacktestDiagnosticsService:
    """回测结束后的诊断总服务，编排单次诊断与多起始点复跑诊断。"""

    def __init__(self) -> None:
        self.single_run = SingleRunDiagnosticsService()
        self.multi_start = MultiStartRerunDiagnosticsService()

    @staticmethod
    def diagnostic_output_path(ctx: RuntimeContext) -> Path:
        return ctx.run_meta_dir / f"{ctx.run_id}_diagnostics.json"

    @staticmethod
    def build_diagnostic_snapshot(report: dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(report, dict):
            return {}
        concentration = report.get("concentration") or {}
        multi_start = report.get("multi_start") or {}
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
        }

    def collect_and_write(
        self,
        ctx: RuntimeContext,
        result: PortfolioRunResult | pd.DataFrame | None,
        strategy,
        *,
        spec,
        execution_policy,
        risk_cfg,
        ensure_meta: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        diagnostics_cfg = getattr(ctx.cfg, "diagnostics", None)
        if not bool(getattr(diagnostics_cfg, "enabled", True)):
            return

        try:
            report = self.single_run.build_report(ctx=ctx, result=result)
            if not isinstance(report, dict):
                return
            merged_df = result.data if isinstance(result, PortfolioRunResult) else None
            if merged_df is None or merged_df.empty:
                return
            report = self.multi_start.maybe_attach(
                report,
                merged_df=merged_df,
                ctx=ctx,
                strategy=strategy,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
            )

            out_path = self.diagnostic_output_path(ctx)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            ctx.diagnostic_report = report
            ctx.diagnostic_path = out_path

            meta = ctx.meta or (ensure_meta() if ensure_meta is not None else {})
            artifacts = meta.setdefault("artifacts", {})
            artifacts["diagnostics_path"] = str(out_path)
            meta["diagnostics"] = self.build_diagnostic_snapshot(report)
            ctx.meta = meta
        except Exception as exc:
            ctx.logger.warning("diagnostics_build_failed run_id=%s error=%s", ctx.run_id, exc)


__all__ = [
    "BacktestDiagnosticsService",
    "MultiStartRerunDiagnosticsService",
    "SingleRunDiagnosticsService",
]
