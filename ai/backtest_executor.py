"""[核心AI组件] 回测执行器

负责在生成的策略上执行完整回测，计算性能指标

功能:
  - 加载策略代码
  - 执行回测引擎
  - 收集性能指标
  - 返回回测摘要

使用示例:
    from ai import BacktestExecutor
    from pathlib import Path

    executor = BacktestExecutor()
    summary = executor.run(
        strategy_path=Path("output/ai_runs/my_strategy.py"),
        start_time="2023-01-01",
        end_time="2025-01-01"
    )

    print(f"累计收益率: {summary['cum_return']:.2%}")
    print(f"夏普比率: {summary['sharpe_ratio']:.4f}")

详见: docs/ai/AI_ARCHITECTURE.md -> BacktestExecutor
"""

from __future__ import annotations

from dataclasses import replace
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Optional

import pandas as pd

from app.backtest_session_service import run_backtest_session_with_overrides
from backtest.diagnostics import build_backtest_diagnostic_report
from backtest.results import PortfolioRunResult
from config import get_config
from core.market_timing import clear_timing_cache
from .logger import get_logger
from .strategy_security import validate_strategy_path_security


class BacktestExecutor:
    """回测执行器"""

    def __init__(self):
        self.logger = get_logger("ai_backtest")
        self._run_result: Optional[PortfolioRunResult] = None
        self._diagnostic_report: Optional[dict] = None

    def get_summary_df(self) -> Optional[pd.DataFrame]:
        run_result = self._run_result
        summary_df = run_result.backtest_summary_df_or_none() if isinstance(run_result, PortfolioRunResult) else None
        if isinstance(summary_df, pd.DataFrame):
            return summary_df.copy()
        return None

    def get_run_result(self) -> Optional[PortfolioRunResult]:
        return self._run_result

    def get_diagnostic_report(self) -> Optional[dict]:
        report = self._diagnostic_report
        if not isinstance(report, dict):
            return None
        return deepcopy(report)

    def _build_diagnostic_rerun_cfg(self, cfg, *, root_dir: Path):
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

    def _run_window_metrics(
        self,
        *,
        cfg,
        strategy_module: str,
        start_time: str,
        end_time: str,
    ) -> dict[str, float]:
        clear_timing_cache()
        outcome = run_backtest_session_with_overrides(
            cfg,
            {
                "strategy.module": strategy_module,
                "backtest.start_time": start_time,
                "backtest.end_time": end_time,
            },
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )
        result = outcome.result
        if result is None:
            reason = str(((outcome.ctx.meta or {}).get("extra") or {}).get("reason") or "backtest_failed")
            raise RuntimeError(f"多起始点窗口回测失败: {reason}")
        merged_df = result.merged_df_or_none()
        if merged_df is None or merged_df.empty:
            raise RuntimeError("多起始点窗口回测结果为空")
        return build_backtest_diagnostic_report(
            merged_df=merged_df,
            artifacts=result.artifacts_or_none(),
            start_time=start_time,
            end_time=end_time,
            multi_start_runner=None,
            multi_start_enabled=False,
        ).get("metrics", {})

    def run(
        self,
        strategy_path: Path,
        start_time: str,
        end_time: str,
    ) -> pd.DataFrame:
        """
        执行回测

        Args:
            strategy_path: 策略文件路径
            start_time: 开始日期 YYYYMMDD
            end_time: 结束日期 YYYYMMDD
        Returns:
            merged_df: 包含sum_net_value列的净值DataFrame

        Raises:
            RuntimeError: 回测执行失败
        """
        self._run_result = None
        self._diagnostic_report = None
        clear_timing_cache()
        strategy_module = str(strategy_path)

        try:
            validate_strategy_path_security(strategy_path)
            self.logger.info(
                "回测开始: strategy=%s start=%s end=%s",
                strategy_path,
                start_time,
                end_time,
            )
        except Exception as e:
            self.logger.exception("策略加载失败: %s", e)
            if isinstance(e, ValueError):
                raise RuntimeError(f"策略安全校验失败: {e}") from None
            raise RuntimeError(f"策略校验失败: {e}") from None

        try:
            cfg = get_config()
            outcome = run_backtest_session_with_overrides(
                cfg,
                {
                    "strategy.module": strategy_module,
                    "backtest.start_time": start_time,
                    "backtest.end_time": end_time,
                },
                raw_print=lambda *args, **kwargs: None,
                print_summary=False,
            )
            run_result = outcome.result
            if run_result is None:
                reason = str(((outcome.ctx.meta or {}).get("extra") or {}).get("reason") or "backtest_failed")
                raise RuntimeError(reason)
        except Exception as e:
            import traceback as _tb
            tb_str = _tb.format_exc()
            self.logger.exception("回测执行失败: %s", e)
            raise RuntimeError(f"回测执行失败: {e}\n{tb_str}") from None

        self._run_result = run_result
        merged_df = run_result.merged_df_or_none()
        if merged_df is None or merged_df.empty:
            self.logger.error("回测结果为空")
            raise RuntimeError("回测结果为空")

        if "sum_net_value" not in merged_df.columns:
            self.logger.error("回测结果缺少sum_net_value列")
            raise RuntimeError("回测结果缺少sum_net_value列")

        diagnostics_cfg = getattr(outcome.ctx.cfg, "diagnostics", None)
        if bool(getattr(diagnostics_cfg, "enabled", True)):
            if bool(getattr(diagnostics_cfg, "multi_start_enabled", False)):
                with tempfile.TemporaryDirectory(prefix="ai_diag_") as tmp_dir:
                    diag_cfg = self._build_diagnostic_rerun_cfg(outcome.ctx.cfg, root_dir=Path(tmp_dir))

                    def _runner(window_start: str, window_end: str) -> dict[str, float]:
                        return self._run_window_metrics(
                            cfg=diag_cfg,
                            strategy_module=strategy_module,
                            start_time=window_start,
                            end_time=window_end,
                        )

                    self._diagnostic_report = build_backtest_diagnostic_report(
                        merged_df=merged_df,
                        artifacts=run_result.artifacts_or_none(),
                        start_time=start_time,
                        end_time=end_time,
                        multi_start_runner=_runner,
                        multi_start_enabled=True,
                        multi_start_step_days=int(getattr(diagnostics_cfg, "multi_start_step_days", 20)),
                        multi_start_window_days=int(getattr(diagnostics_cfg, "multi_start_window_days", 250)),
                        multi_start_max_starts=int(getattr(diagnostics_cfg, "multi_start_max_starts", 8)),
                        robust_lambda=float(getattr(diagnostics_cfg, "robust_lambda", 0.5)),
                        robust_gamma=float(getattr(diagnostics_cfg, "robust_gamma", 1.0)),
                    )
            else:
                self._diagnostic_report = build_backtest_diagnostic_report(
                    merged_df=merged_df,
                    artifacts=run_result.artifacts_or_none(),
                    start_time=start_time,
                    end_time=end_time,
                    multi_start_runner=None,
                    multi_start_enabled=False,
                    multi_start_step_days=int(getattr(diagnostics_cfg, "multi_start_step_days", 20)),
                    multi_start_window_days=int(getattr(diagnostics_cfg, "multi_start_window_days", 250)),
                    multi_start_max_starts=int(getattr(diagnostics_cfg, "multi_start_max_starts", 8)),
                    robust_lambda=float(getattr(diagnostics_cfg, "robust_lambda", 0.5)),
                    robust_gamma=float(getattr(diagnostics_cfg, "robust_gamma", 1.0)),
                )

        self.logger.info("回测完成: rows=%s", len(merged_df))
        return merged_df
