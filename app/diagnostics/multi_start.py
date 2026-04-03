from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import is_dataclass, replace
from pathlib import Path
from typing import Any

import pandas as pd

from backtest.diagnostics import (
    attach_multi_start_to_diagnostic_report,
    build_backtest_multi_start_summary,
    build_backtest_single_run_report,
)
from backtest.portfolio_runner import run_portfolio_backtest_result
from config import AppConfig
from core.runtime_reset import reset_runtime_state

from ..runtime import RuntimeContext


def build_multi_start_rerun_cfg(cfg: AppConfig, *, root_dir: Path) -> AppConfig:
    if not is_dataclass(cfg) or not is_dataclass(getattr(cfg, "run", None)) or not is_dataclass(
        getattr(cfg, "paths", None)
    ):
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


def resolve_multi_start_report_kwargs(
    diagnostics_cfg,
    *,
    multi_start_enabled: bool,
) -> dict[str, Any]:
    return {
        "multi_start_enabled": bool(multi_start_enabled),
        "multi_start_step_days": int(getattr(diagnostics_cfg, "multi_start_step_days", 20)),
        "multi_start_window_days": int(getattr(diagnostics_cfg, "multi_start_window_days", 250)),
        "multi_start_max_starts": int(getattr(diagnostics_cfg, "multi_start_max_starts", 8)),
        "robust_lambda": float(getattr(diagnostics_cfg, "robust_lambda", 0.5)),
        "robust_gamma": float(getattr(diagnostics_cfg, "robust_gamma", 1.0)),
    }


def run_multi_start_window_metrics(
    *,
    strategy,
    cfg: AppConfig,
    spec,
    execution_policy,
    risk_cfg,
    start_time: str,
    end_time: str,
) -> dict[str, float]:
    reset_runtime_state(strategy=strategy, clear_strategy_cache=False)
    result = run_portfolio_backtest_result(
        start_time,
        end_time,
        trade_func=strategy.trade_function,
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        strategy=strategy,
    )
    merged_df = result.merged_df_or_none()
    if merged_df is None or merged_df.empty:
        raise RuntimeError("多起始点窗口回测结果为空")
    metrics = build_backtest_single_run_report(
        merged_df=merged_df,
        artifacts=result.artifacts_or_none(),
        start_time=start_time,
        end_time=end_time,
    ).get("metrics", {})
    return metrics if isinstance(metrics, dict) else {}


def maybe_attach_multi_start_summary(
    report: dict[str, Any],
    *,
    merged_df: pd.DataFrame,
    ctx: RuntimeContext,
    strategy,
    spec,
    execution_policy,
    risk_cfg,
    window_metrics_runner: Callable[..., dict[str, float]],
) -> dict[str, Any]:
    diagnostics_cfg = getattr(ctx.cfg, "diagnostics", None)
    if not bool(getattr(diagnostics_cfg, "multi_start_enabled", False)):
        return report

    with tempfile.TemporaryDirectory(prefix="backtest_diag_") as tmp_dir:
        diag_cfg = build_multi_start_rerun_cfg(ctx.cfg, root_dir=Path(tmp_dir))

        def _runner(window_start: str, window_end: str) -> dict[str, float]:
            return window_metrics_runner(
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
            **resolve_multi_start_report_kwargs(
                diagnostics_cfg,
                multi_start_enabled=True,
            ),
        )
    return attach_multi_start_to_diagnostic_report(
        report,
        multi_start_summary=multi_start_summary,
    )


class MultiStartRerunDiagnosticsService:
    """只负责多起始点窗口复跑与稳健性摘要。"""

    @staticmethod
    def build_rerun_cfg(cfg: AppConfig, *, root_dir: Path) -> AppConfig:
        return build_multi_start_rerun_cfg(cfg, root_dir=root_dir)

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
        return run_multi_start_window_metrics(
            strategy=strategy,
            cfg=cfg,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            start_time=start_time,
            end_time=end_time,
        )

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
        return maybe_attach_multi_start_summary(
            report,
            merged_df=merged_df,
            ctx=ctx,
            strategy=strategy,
            spec=spec,
            execution_policy=execution_policy,
            risk_cfg=risk_cfg,
            window_metrics_runner=self.run_window_metrics,
        )


__all__ = [
    "MultiStartRerunDiagnosticsService",
    "build_multi_start_rerun_cfg",
    "maybe_attach_multi_start_summary",
    "resolve_multi_start_report_kwargs",
    "run_multi_start_window_metrics",
]
