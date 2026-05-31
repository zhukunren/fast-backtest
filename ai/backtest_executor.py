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

import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Optional

import pandas as pd

from app.backtest_session_service import run_backtest_session_with_overrides
from app.diagnostics.multi_start import build_multi_start_rerun_cfg, resolve_multi_start_report_kwargs
from app.session_metadata import read_session_meta_reason
from backtest.diagnostics import build_backtest_diagnostic_report
from backtest.results import PortfolioArtifacts, PortfolioRunResult, PortfolioStageResult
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

    def _portfolio_result_from_session_result(self, result: object) -> PortfolioRunResult:
        if isinstance(result, PortfolioRunResult):
            return result
        merged_df = _engine_v2_net_value_frame(result)
        if merged_df is None or merged_df.empty:
            raise ValueError("Engine V2 session result does not expose a non-empty net value curve.")
        diagnostics = _engine_v2_diagnostics(result)
        artifacts = PortfolioArtifacts(
            stage=PortfolioStageResult(
                merged_df=merged_df,
                diagnostics=diagnostics,
            )
        )
        signal_stock_count = _engine_v2_signal_stock_count(result)
        return PortfolioRunResult.from_data(
            mode="curve",
            data=merged_df,
            artifacts=artifacts,
            signal_stock_count=signal_stock_count,
        )

    def get_diagnostic_report(self) -> Optional[dict]:
        report = self._diagnostic_report
        if not isinstance(report, dict):
            return None
        return deepcopy(report)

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
                "run.engine": "v1",
            },
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )
        result = outcome.result
        if result is None:
            reason = read_session_meta_reason(outcome.ctx.meta)
            raise RuntimeError(f"多起始点窗口回测失败: {reason}")
        try:
            merged_df = result.require_net_value_df()
        except ValueError as exc:
            raise RuntimeError(f"多起始点窗口回测失败: {exc}") from None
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
            session_result = outcome.result
            if session_result is None:
                reason = read_session_meta_reason(outcome.ctx.meta)
                raise RuntimeError(reason)
            run_result = self._portfolio_result_from_session_result(session_result)
        except Exception as e:
            import traceback as _tb
            tb_str = _tb.format_exc()
            self.logger.exception("回测执行失败: %s", e)
            raise RuntimeError(f"回测执行失败: {e}\n{tb_str}") from None

        self._run_result = run_result
        try:
            merged_df = run_result.require_net_value_df()
        except ValueError as exc:
            self.logger.error(str(exc))
            raise RuntimeError(str(exc)) from None

        diagnostics_cfg = getattr(outcome.ctx.cfg, "diagnostics", None)
        if bool(getattr(diagnostics_cfg, "enabled", True)):
            if bool(getattr(diagnostics_cfg, "multi_start_enabled", False)):
                with tempfile.TemporaryDirectory(prefix="ai_diag_") as tmp_dir:
                    diag_cfg = build_multi_start_rerun_cfg(outcome.ctx.cfg, root_dir=Path(tmp_dir))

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
                        **resolve_multi_start_report_kwargs(
                            diagnostics_cfg,
                            multi_start_enabled=True,
                        ),
                    )
            else:
                self._diagnostic_report = build_backtest_diagnostic_report(
                    merged_df=merged_df,
                    artifacts=run_result.artifacts_or_none(),
                    start_time=start_time,
                    end_time=end_time,
                    multi_start_runner=None,
                    **resolve_multi_start_report_kwargs(
                        diagnostics_cfg,
                        multi_start_enabled=False,
                    ),
                )

        self.logger.info("回测完成: rows=%s", len(merged_df))
        return merged_df


def _engine_v2_net_value_frame(result: object) -> pd.DataFrame | None:
    run_result = getattr(result, "run_result", result)
    diagnostics = getattr(run_result, "diagnostics", {}) or {}
    curve = diagnostics.get("curve") if isinstance(diagnostics, dict) else None
    if isinstance(curve, list) and curve:
        rows = []
        for item in curve:
            if not isinstance(item, dict):
                continue
            trade_date = item.get("trade_date")
            equity = item.get("equity")
            if trade_date is None or equity is None:
                continue
            rows.append(
                {
                    "trade_date": pd.Timestamp(str(trade_date)),
                    "sum_net_value": _engine_v2_net_value_from_equity(run_result, equity),
                    "equity": float(equity),
                }
            )
        if rows:
            return pd.DataFrame(rows)

    ledger = tuple(getattr(run_result, "ledger", ()) or ())
    if not ledger:
        return None
    rows = []
    for snapshot in sorted(ledger, key=lambda item: str(getattr(item, "trade_date", ""))):
        equity = float(getattr(snapshot, "equity", 0.0) or 0.0)
        rows.append(
            {
                "trade_date": pd.Timestamp(str(getattr(snapshot, "trade_date", "") or "")),
                "sum_net_value": _engine_v2_net_value_from_equity(run_result, equity),
                "equity": equity,
            }
        )
    return pd.DataFrame(rows)


def _engine_v2_diagnostics(result: object) -> dict:
    diagnostics = dict(getattr(result, "diagnostics", {}) or {})
    if "production_runner_mode" not in diagnostics and "root_v2_runner_mode" in diagnostics:
        diagnostics["production_runner_mode"] = diagnostics["root_v2_runner_mode"]
    return diagnostics


def _engine_v2_net_value_from_equity(run_result: object, equity: object) -> float:
    request = getattr(run_result, "request", None)
    run_spec = getattr(request, "run_spec", None)
    initial_cash = float(getattr(run_spec, "initial_cash", 0.0) or 0.0)
    return float(equity) / initial_cash if initial_cash else 0.0


def _engine_v2_signal_stock_count(result: object) -> int:
    run_result = getattr(result, "run_result", result)
    diagnostics = getattr(run_result, "diagnostics", {}) or {}
    if isinstance(diagnostics, dict):
        count = diagnostics.get("v2_native_price_frame_loaded_count")
        if count is not None:
            return int(count)
    request = getattr(run_result, "request", None)
    market_data = getattr(request, "market_data", None)
    universe_info = getattr(market_data, "universe_info", None)
    symbols = getattr(universe_info, "symbols", ()) or ()
    return len(tuple(symbols))
