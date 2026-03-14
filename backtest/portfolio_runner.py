"""
Portfolio backtest orchestration.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import pandas as pd

from core.global_store import MemoryStore, require_store
from core.logging_utils import log_info, log_metric, log_warn
from core.strategy_spec import write_strategy_spec
from core.timing import StageTimer

from .context import BacktestContext, create_backtest_context
from .engine import backtest_all_stocks
from .metrics import compute_max_drawdown
from .netvalue.merge import merge_net_value_from_trading_dfs
from .signal.processor import save_signal_data


def _extract_signal_codes(items: list[object]) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        code_val = item.get("stock_code") or item.get("代码")
        if code_val is None:
            continue
        code = str(code_val).strip()
        if not code or code in seen:
            continue
        seen.add(code)
        codes.append(code)
    return codes


def _get_topn_trade_segments_summary_df(store) -> pd.DataFrame | None:
    signals = getattr(store, "signals", None)
    df = getattr(signals, "topn_trade_segments_summary_df", None)
    return df if isinstance(df, pd.DataFrame) else None


def _get_actual_trade_segments_summary_df(store) -> pd.DataFrame | None:
    portfolio = getattr(store, "portfolio", None)
    df = getattr(portfolio, "trade_segments_summary_df", None)
    return df if isinstance(df, pd.DataFrame) else None


def _clear_topn_trade_segments_summary(store) -> None:
    signals = getattr(store, "signals", None)
    if signals is None:
        return
    signals.topn_trade_segments_df = pd.DataFrame()
    signals.topn_trade_segments_summary_df = pd.DataFrame()


def _sum_col_from_df(df: pd.DataFrame, name: str) -> float:
    if df is None or df.empty or name not in df.columns:
        return 0.0
    return float(pd.to_numeric(df[name], errors="coerce").fillna(0).sum())


def run_single_stock(*args, **kwargs):
    from .single_runner import run_single_stock as _run_single_stock

    return _run_single_stock(*args, **kwargs)


def build_trade_segments(*args, **kwargs):
    from .allocation.allocator import build_trade_segments as _build_trade_segments

    return _build_trade_segments(*args, **kwargs)


def run_broker_portfolio(*args, **kwargs):
    from .broker.runner import run_broker_portfolio as _run_broker_portfolio

    return _run_broker_portfolio(*args, **kwargs)


def build_assess_summary(*args, **kwargs):
    from .evaluation.assess import build_assess_summary as _build_assess_summary

    return _build_assess_summary(*args, **kwargs)


def attach_topn_trade_segments_summary(*args, **kwargs):
    from .evaluation.assess import attach_topn_trade_segments_summary as _attach_topn_trade_segments_summary

    return _attach_topn_trade_segments_summary(*args, **kwargs)


def build_actual_trade_segments_summary_from_broker(*args, **kwargs):
    from .evaluation.assess import (
        build_actual_trade_segments_summary_from_broker as _build_actual_trade_segments_summary_from_broker,
    )

    return _build_actual_trade_segments_summary_from_broker(*args, **kwargs)


def build_actual_trade_segments_from_broker(*args, **kwargs):
    from .evaluation.assess import build_actual_trade_segments_from_broker as _build_actual_trade_segments_from_broker

    return _build_actual_trade_segments_from_broker(*args, **kwargs)


def evaluate_topn_signal_trade_segments(*args, **kwargs):
    from .evaluation.topn_signal_segments import evaluate_topn_signal_trade_segments as _evaluate_topn_signal_trade_segments

    return _evaluate_topn_signal_trade_segments(*args, **kwargs)


def plot_net_value(*args, **kwargs):
    from .netvalue.plot import plot_net_value as _plot_net_value

    return _plot_net_value(*args, **kwargs)


class PortfolioBacktestRunner:
    def __init__(
        self,
        *,
        ctx: BacktestContext,
        start_time: str,
        end_time: str,
        trade_func: callable,
    ) -> None:
        self.ctx = ctx
        self.start_time = start_time
        self.end_time = end_time
        self.trade_func = trade_func
        self.logger = ctx.logger
        self.run_id = ctx.run_id

        self.cfg = ctx.cfg
        self.store = ctx.store
        self.fast_pipeline = ctx.fast_pipeline
        self.spec = ctx.spec
        self.execution_policy = ctx.execution_policy
        self.output_root = Path(self.cfg.paths.signal_data).parent
        self.timer = StageTimer(enabled=bool(self.cfg.run.profile_timing))

    def run(self) -> Optional[pd.DataFrame]:
        self._log_run_header()
        self._write_strategy_spec()
        mode = getattr(self.cfg.run, "run_mode", "curve")
        if mode == "single":
            result = run_single_stock(
                cfg=self.cfg,
                spec=self.spec,
                start_time=self.start_time,
                end_time=self.end_time,
                trade_func=self.trade_func,
                execution_policy=self.execution_policy,
                logger=self.logger,
            )
        elif mode == "assess":
            result = self._run_assess_mode()
        else:
            result = self._run_curve_mode()
        self._print_timing_summary()
        return result

    def _run_signal_pipeline(
        self,
        *,
        compute_metrics_override: bool,
        build_trade_segments: bool,
        no_signal_warn: str,
        topn_empty_warn: str,
        log_empty_info: bool,
    ):
        with self.timer.measure("backtest_all_stocks"):
            results = backtest_all_stocks(
                self.start_time,
                self.end_time,
                self.trade_func,
                store=self.store,
                execution_policy=self.execution_policy,
                compute_metrics_override=compute_metrics_override,
                ctx=self.ctx,
            )

        signal_codes = _extract_signal_codes(results)
        if not signal_codes:
            log_warn(no_signal_warn, self.logger)
            if log_empty_info and self.logger is not None:
                self.logger.info("no_signal run_id=%s", self.run_id)
            return results, signal_codes, None, None

        with self.timer.measure("save_signal_data"):
            top10_df, trade_days = save_signal_data(
                build_trade_segments=build_trade_segments,
                return_data=True,
                start_time=self.start_time,
                end_time=self.end_time,
                trade_func=self.trade_func,
                allowed_stock_codes=set(signal_codes),
                store=self.store,
                execution_policy=self.execution_policy,
                ctx=self.ctx,
                logger=self.logger,
            )
        if top10_df is None or top10_df.empty:
            log_warn(topn_empty_warn, self.logger)
            if log_empty_info and self.logger is not None:
                self.logger.info("top10_empty run_id=%s", self.run_id)
            return results, signal_codes, None, None
        return results, signal_codes, top10_df, trade_days

    def _run_curve_mode(self) -> Optional[pd.DataFrame]:
        t0 = time.time()
        results, _signal_codes, top10_df, trade_days = self._run_signal_pipeline(
            compute_metrics_override=bool(self.cfg.run.compute_metrics),
            build_trade_segments=bool(self.cfg.run.build_trade_segments),
            no_signal_warn="本次回测未产生任何信号，跳过后续流程",
            topn_empty_warn="Top10 信号为空，跳过组合净值计算",
            log_empty_info=True,
        )

        if bool(self.cfg.run.compute_metrics):
            self._print_backtest_summary_stats(results)
        if top10_df is None:
            return None

        merged_df = self._run_portfolio_stage(top10_df=top10_df, trade_days=trade_days)
        self._print_final_summary(merged_df=merged_df, signal_stock_count=len(results), start_ts=t0)
        return merged_df

    def _run_assess_mode(self) -> Optional[pd.DataFrame]:
        stock_results, signal_codes, top10_df, trade_days = self._run_signal_pipeline(
            compute_metrics_override=False,
            build_trade_segments=False,
            no_signal_warn="assess: 未产生任何信号，无法评估平均每笔收益率",
            topn_empty_warn="assess: TopN 信号为空，无法评估平均每笔收益率",
            log_empty_info=False,
        )
        if top10_df is None:
            return None

        try:
            evaluate_topn_signal_trade_segments(
                top10_df,
                store=self.store,
                execution_policy=self.execution_policy,
                cfg=self.cfg,
                logger=self.logger,
                trade_days=trade_days,
            )
        except Exception as exc:
            _clear_topn_trade_segments_summary(self.store)
            log_warn(f"assess: TopN后交易段评估失败，已跳过附加统计: {exc}", self.logger)

        assess_stock_codes = None
        if "stock_code" in top10_df.columns:
            assess_stock_codes = {
                str(code).strip()
                for code in top10_df["stock_code"].astype(str).tolist()
                if str(code).strip()
            }
        assess_stock_count = len(assess_stock_codes) if assess_stock_codes is not None else len(signal_codes)

        trading_dfs, merged_df = self._run_portfolio_stage(
            top10_df=top10_df,
            trade_days=trade_days,
            return_trading_dfs=True,
        )
        summary_df = build_assess_summary(
            self.ctx,
            stock_results=None,
            trading_dfs=trading_dfs,
            merged_df=merged_df,
            assess_stock_count=assess_stock_count,
            assess_stock_codes=assess_stock_codes,
        )
        summary_df = attach_topn_trade_segments_summary(
            summary_df,
            _get_topn_trade_segments_summary_df(self.store),
        )

        if summary_df is None or summary_df.empty:
            return None
        self.store.signals.backtest_summary_df = summary_df
        return summary_df

    def _log_run_header(self) -> None:
        log_info(
            f"[STRATEGY] TopN={int(self.spec.top_n)} "
            f"sort_spec={list(self.spec.sort_spec)} "
            f"portfolio={int(self.spec.portfolio_num_j)}x{int(self.spec.portfolio_num_i)}",
            self.logger,
        )
        if self.logger is None:
            return
        self.logger.info(
            "run_portfolio_backtest start run_id=%s start=%s end=%s fast=%s",
            self.run_id,
            self.start_time,
            self.end_time,
            self.fast_pipeline,
        )
        p = self.execution_policy
        self.logger.info(
            "execution_policy buy_timing=%s sell_timing=%s shift_t1_sell=%s allow_intraday=%s",
            p.buy_timing,
            p.sell_timing,
            p.shift_t1_sell,
            p.allow_intraday,
        )

    def _write_strategy_spec(self) -> None:
        Path(self.cfg.paths.signal_data).mkdir(parents=True, exist_ok=True)
        write_strategy_spec(Path(self.cfg.paths.signal_data) / "strategy_spec.json", self.spec)

    def _print_backtest_summary_stats(self, items: list[object]) -> None:
        if not items:
            return
        rows = [r for r in items if isinstance(r, dict)]
        if not rows:
            return
        df_summary = pd.DataFrame(rows)
        if df_summary.empty:
            return

        log_metric("signal_stock_count", logger=self.logger, count=len(df_summary))

        def _sum_col(name: str) -> float:
            if name not in df_summary.columns:
                return 0.0
            return float(pd.to_numeric(df_summary[name], errors="coerce").fillna(0).sum())

        trade_cnt = _sum_col("交易笔数")
        pos_cnt = _sum_col("收益率为正的交易笔数")
        neg_cnt = _sum_col("收益率为负的交易笔数")
        zero_cnt = _sum_col("收益率为0的交易笔数")
        trade_mul = _sum_col("单笔平均收益率*交易笔数")

        if trade_cnt:
            avg_rate = trade_mul / trade_cnt
            log_metric("trade_count", logger=self.logger, count=int(trade_cnt))
            log_metric("avg_trade_return", logger=self.logger, value=f"{avg_rate:.2%}")
        else:
            log_metric("trade_count", logger=self.logger, count=0)
            log_metric("avg_trade_return", logger=self.logger, value="N/A")

        if pos_cnt or neg_cnt or zero_cnt:
            log_metric("trade_positive", logger=self.logger, count=int(pos_cnt))
            log_metric("trade_negative", logger=self.logger, count=int(neg_cnt))
            log_metric("trade_zero", logger=self.logger, count=int(zero_cnt))
            if trade_cnt:
                win_rate = pos_cnt / trade_cnt
                log_metric("win_rate", logger=self.logger, value=f"{win_rate * 100:.2f}%")
            else:
                log_metric("win_rate", logger=self.logger, value="N/A")

    def _run_portfolio_stage(
        self,
        *,
        top10_df: pd.DataFrame,
        trade_days: list[str],
        return_trading_dfs: bool = False,
    ):
        use_broker = str(getattr(self.cfg.portfolio, "engine", "legacy")).lower() == "broker"
        if use_broker:
            with self.timer.measure("broker_portfolio"):
                merged_df = run_broker_portfolio(
                    top10_df,
                    trade_days,
                    store=self.store,
                    logger=self.logger,
                    run_id=self.run_id,
                    log_dir=self.output_root / "logs",
                    ctx=self.ctx,
                )
            self.store.portfolio.trade_segments_df = build_actual_trade_segments_from_broker(self.ctx)
            self.store.portfolio.trade_segments_summary_df = build_actual_trade_segments_summary_from_broker(
                self.ctx,
                prefix="实际交易段",
            )
            if return_trading_dfs:
                return None, merged_df
            return merged_df

        with self.timer.measure("build_trade_segments"):
            trading_dfs = build_trade_segments(
                clear_outputs=self.cfg.run.clear_outputs,
                signal_df=top10_df,
                trade_days=trade_days,
                trade_func=self.trade_func,
                store=self.store,
                execution_policy=self.execution_policy,
                ctx=self.ctx,
            )
        if return_trading_dfs:
            return trading_dfs, None
        with self.timer.measure("merge_net_value"):
            merged_df = merge_net_value_from_trading_dfs(
                trading_dfs,
                store=self.store,
                trade_days=trade_days,
                execution_policy=self.execution_policy,
                ctx=self.ctx,
            )
        return merged_df

    def _print_final_summary(self, *, merged_df: Optional[pd.DataFrame], signal_stock_count: int, start_ts: float) -> None:
        if merged_df is None or merged_df.empty:
            return
        final_net_value = merged_df["sum_net_value"].iloc[-1]
        max_drawdown = compute_max_drawdown(merged_df["sum_net_value"])

        log_info("=" * 50, self.logger)
        log_info(f"回测周期: {self.start_time} ~ {self.end_time}", self.logger)
        log_info(f"出现买入信号的股票数量: {signal_stock_count}", self.logger)
        log_info(f"累计收益率: {(final_net_value - 1) * 100:.2f}%", self.logger)
        log_info(f"最大回撤: {max_drawdown * 100:.2f}%", self.logger)
        actual_summary_df = _get_actual_trade_segments_summary_df(self.store)
        if actual_summary_df is not None and not actual_summary_df.empty:
            actual_trade_cnt = int(_sum_col_from_df(actual_summary_df, "实际交易段交易笔数"))
            actual_avg = _sum_col_from_df(actual_summary_df, "实际交易段平均每笔收益率")
            actual_win_rate = _sum_col_from_df(actual_summary_df, "实际交易段胜率")
            log_info(f"实际交易段交易笔数: {actual_trade_cnt}", self.logger)
            log_info(f"实际交易段平均每笔收益率: {actual_avg * 100:.2f}%", self.logger)
            log_info(f"实际交易段胜率: {actual_win_rate * 100:.2f}%", self.logger)
        log_info(f"总耗时: {time.time() - start_ts:.2f}秒", self.logger)

        if self.logger is not None:
            self.logger.info(
                "run_portfolio_backtest summary run_id=%s return=%.6f drawdown=%.6f duration=%.2f",
                self.run_id,
                final_net_value - 1,
                max_drawdown,
                time.time() - start_ts,
            )
        if bool(self.cfg.run.plot_net_value):
            with self.timer.measure("plot_net_value"):
                plot_net_value(merged_df)

    def _print_timing_summary(self) -> None:
        if not (self.timer.enabled and self.timer.times):
            return
        summary = ", ".join(self.timer.summary())
        log_info(f"[PROFILE] stage timings: {summary}", self.logger)
        if self.logger is not None:
            self.logger.info("profile_timing run_id=%s %s", self.run_id, summary)


def run_portfolio_backtest(
    start_time: str,
    end_time: str,
    trade_func: callable,
    *,
    store: MemoryStore,
    cfg=None,
    spec=None,
    execution_policy=None,
    risk_cfg=None,
    logger=None,
    run_id: str | None = None,
) -> Optional[pd.DataFrame]:
    store = require_store(store, name="run_portfolio_backtest")
    if cfg is None or spec is None or execution_policy is None or risk_cfg is None:
        raise ValueError("run_portfolio_backtest 需要显式传入 cfg/spec/execution_policy/risk_cfg。")
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        store=store,
        logger=logger,
        run_id=run_id,
    )
    runner = PortfolioBacktestRunner(
        ctx=ctx,
        start_time=start_time,
        end_time=end_time,
        trade_func=trade_func,
    )
    return runner.run()

