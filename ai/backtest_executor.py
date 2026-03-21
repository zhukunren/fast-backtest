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
        strategy_path=Path("ai/output/ai_runs/my_strategy.py"),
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

from backtest.diagnostics import build_backtest_diagnostic_report
from backtest.portfolio_runner import run_portfolio_backtest_result
from backtest.run_result import PortfolioRunResult
from config import get_config
from core.execution_policy import get_execution_policy
from core.global_store import MemoryStore, clear_memory_outputs, create_store
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from strategies import load_strategy
from core.market_timing import clear_timing_cache
from .logger import get_logger
from .strategy_security import validate_strategy_path_security


class BacktestExecutor:
    """回测执行器"""

    def __init__(self):
        self.logger = get_logger("ai_backtest")
        self._store: Optional[MemoryStore] = None
        self._run_result: Optional[PortfolioRunResult] = None
        self._diagnostic_report: Optional[dict] = None

    def get_summary_df(self) -> Optional[pd.DataFrame]:
        run_result = self._run_result
        if (
            isinstance(run_result, PortfolioRunResult)
            and run_result.mode == "assess"
            and isinstance(run_result.data, pd.DataFrame)
            and not run_result.data.empty
        ):
            return run_result.data.copy()
        store = self._store
        if store is None or store.signals.backtest_summary_df is None:
            return None
        return store.signals.backtest_summary_df.copy()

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
        strategy,
        cfg,
        spec,
        execution_policy,
        risk_cfg,
        start_time: str,
        end_time: str,
    ) -> dict[str, float]:
        store = create_store()
        clear_timing_cache()
        clear_memory_outputs(store=store)
        result = run_portfolio_backtest_result(
            start_time=start_time,
            end_time=end_time,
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
        return build_backtest_diagnostic_report(
            merged_df=merged_df,
            artifacts=result.artifacts,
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
        # 清理内存缓存
        store = create_store()
        self._store = store
        self._run_result = None
        self._diagnostic_report = None
        clear_timing_cache()
        clear_memory_outputs(store=store)

        # 动态加载策略
        try:
            validate_strategy_path_security(strategy_path)
            self.logger.info(
                "回测开始: strategy=%s start=%s end=%s",
                strategy_path,
                start_time,
                end_time,
            )
            strategy = load_strategy(str(strategy_path))
        except Exception as e:
            self.logger.exception("策略加载失败: %s", e)
            if isinstance(e, ValueError):
                raise RuntimeError(f"策略安全校验失败: {e}") from None
            raise RuntimeError(f"策略加载失败: {e}") from None

        # 执行回测
        try:
            cfg = get_config()
            spec = get_strategy_spec(module=strategy)
            execution_policy = get_execution_policy(cfg)
            risk_cfg = get_strategy_risk_config(module=strategy)
            run_result = run_portfolio_backtest_result(
                start_time=start_time,
                end_time=end_time,
                trade_func=strategy.trade_function,
                store=store,
                cfg=cfg,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                strategy=strategy,
            )
        except Exception as e:
            import traceback as _tb
            tb_str = _tb.format_exc()
            self.logger.exception("回测执行失败: %s", e)
            raise RuntimeError(f"回测执行失败: {e}\n{tb_str}") from None

        self._run_result = run_result
        merged_df = run_result.data
        if merged_df is None or merged_df.empty:
            self.logger.error("回测结果为空")
            raise RuntimeError("回测结果为空")

        if "sum_net_value" not in merged_df.columns:
            self.logger.error("回测结果缺少sum_net_value列")
            raise RuntimeError("回测结果缺少sum_net_value列")

        diagnostics_cfg = getattr(cfg, "diagnostics", None)
        if bool(getattr(diagnostics_cfg, "enabled", True)):
            if bool(getattr(diagnostics_cfg, "multi_start_enabled", False)):
                with tempfile.TemporaryDirectory(prefix="ai_diag_") as tmp_dir:
                    diag_cfg = self._build_diagnostic_rerun_cfg(cfg, root_dir=Path(tmp_dir))

                    def _runner(window_start: str, window_end: str) -> dict[str, float]:
                        return self._run_window_metrics(
                            strategy=strategy,
                            cfg=diag_cfg,
                            spec=spec,
                            execution_policy=execution_policy,
                            risk_cfg=risk_cfg,
                            start_time=window_start,
                            end_time=window_end,
                        )

                    self._diagnostic_report = build_backtest_diagnostic_report(
                        merged_df=merged_df,
                        artifacts=run_result.artifacts,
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
                    artifacts=run_result.artifacts,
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
