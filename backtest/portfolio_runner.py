"""
Portfolio backtest orchestration.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import pandas as pd

from config import get_config
from core import (
    ExecutionContext,
    ExecutionPolicy,
    MemoryStore,
    DataValidationError,
    get_execution_context,
    get_strategy_risk_config,
    get_strategy_spec,
    write_strategy_spec,
)
from core.global_store import require_store
from core.logging_utils import log_info, log_metric, log_warn
from core.pipeline_io import is_fast_pipeline
from core.timing import StageTimer

from .broker_engine import run_broker_portfolio
from .engine import backtest_all_stocks, backtest_one_stock
from .engine_metrics import build_trades_from_signals
from .metrics import compute_max_drawdown
from .net_value_positions import add_position_and_returns_cash, add_position_and_returns_close_auto
from .net_value_processor import merge_net_value_from_trading_dfs, plot_net_value
from .risk_control import apply_risk_control
from .signal_processor import save_signal_data
from .trading_allocator import build_trade_segments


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


class PortfolioBacktestRunner:
    def __init__(
        self,
        *,
        start_time: str,
        end_time: str,
        trade_func: callable,
        store: MemoryStore,
        logger=None,
        run_id: str | None = None,
    ) -> None:
        self.start_time = start_time
        self.end_time = end_time
        self.trade_func = trade_func
        self.logger = logger
        self.run_id = run_id

        self.cfg = get_config()
        self.store = require_store(store, name="run_portfolio_backtest")
        self.fast_pipeline = is_fast_pipeline(self.cfg)
        self.spec = get_strategy_spec()
        self.ctx: ExecutionContext = get_execution_context(self.cfg)
        self.execution_policy: ExecutionPolicy = self.ctx.execution_policy
        self.output_root = Path(self.cfg.paths.signal_data).parent
        self.timer = StageTimer(enabled=bool(self.cfg.run.profile_timing))

    def run(self) -> Optional[pd.DataFrame]:
        self._log_run_header()
        self._write_strategy_spec()
        mode = getattr(self.cfg.run, "run_mode", "curve")
        if mode == "single":
            result = self._run_single_mode()
        elif mode == "assess":
            result = self._run_assess_mode()
        else:
            result = self._run_curve_mode()
        self._print_timing_summary()
        return result

    def _run_curve_mode(self) -> Optional[pd.DataFrame]:
        t0 = time.time()

        with self.timer.measure("backtest_all_stocks"):
            results = backtest_all_stocks(
                self.start_time,
                self.end_time,
                self.trade_func,
                store=self.store,
                execution_policy=self.execution_policy,
                compute_metrics_override=bool(self.cfg.run.compute_metrics),
            )

        if bool(self.cfg.run.compute_metrics):
            self._print_backtest_summary_stats(results)

        signal_codes = _extract_signal_codes(results)
        if not signal_codes:
            log_warn("本次回测未产生任何信号，跳过后续流程", self.logger)
            if self.logger is not None:
                self.logger.info("no_signal run_id=%s", self.run_id)
            return None

        with self.timer.measure("save_signal_data"):
            top10_df, trade_days = save_signal_data(
                build_trade_segments=self.cfg.run.build_trade_segments,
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
            log_warn("Top10 信号为空，跳过组合净值计算", self.logger)
            if self.logger is not None:
                self.logger.info("top10_empty run_id=%s", self.run_id)
            return None

        merged_df = self._run_portfolio_stage(top10_df=top10_df, trade_days=trade_days)
        self._print_final_summary(merged_df=merged_df, signal_stock_count=len(results), start_ts=t0)
        return merged_df

    def _run_assess_mode(self) -> Optional[pd.DataFrame]:
        with self.timer.measure("backtest_all_stocks"):
            results = backtest_all_stocks(
                self.start_time,
                self.end_time,
                self.trade_func,
                store=self.store,
                execution_policy=self.execution_policy,
                compute_metrics_override=False,
            )

        signal_codes = _extract_signal_codes(results)
        if not signal_codes:
            log_warn("assess: 未产生任何信号，无法评估平均每笔收益率", self.logger)
            return None

        with self.timer.measure("save_signal_data"):
            top10_df, trade_days = save_signal_data(
                build_trade_segments=False,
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
            log_warn("assess: TopN 信号为空，无法评估平均每笔收益率", self.logger)
            return None

        trading_dfs, merged_df = self._run_portfolio_stage(
            top10_df=top10_df,
            trade_days=trade_days,
            return_trading_dfs=True,
        )
        assess_stock_count = int(top10_df["stock_code"].nunique()) if "stock_code" in top10_df.columns else len(signal_codes)
        engine = str(getattr(self.cfg.portfolio, "engine", "legacy")).lower()
        if trading_dfs is not None:
            summary_df = self._build_assess_summary_from_segments(
                trading_dfs,
                assess_stock_count=assess_stock_count,
            )
        elif engine == "broker":
            summary_df = self._build_assess_summary_from_broker(
                merged_df=merged_df,
                assess_stock_count=assess_stock_count,
            )
        else:
            raise DataValidationError(
                "assess 模式要求存在可评估交易；"
                f"当前 portfolio.engine={engine!r} 未产出可用交易流水。"
            )

        if summary_df is None or summary_df.empty:
            return None
        self.store.signals.backtest_summary_df = summary_df
        return summary_df

    def _slot_initial_capital(self) -> float:
        slots = int(self.spec.portfolio_num_j) * int(self.spec.portfolio_num_i)
        total = float(getattr(self.cfg.portfolio, "initial_capital", 1.0) or 1.0)
        if slots <= 0:
            slots = 1
        return total / slots

    def _build_assess_weight_map(self, trading_df: pd.DataFrame) -> dict[pd.Timestamp, float]:
        risk_cfg = get_strategy_risk_config()
        if str(getattr(self.cfg.portfolio, "engine", "legacy")).lower() == "slot":
            processed_df = add_position_and_returns_cash(
                trading_df,
                initial_capital=self._slot_initial_capital(),
                execution_policy=self.execution_policy,
            )
        else:
            processed_df = add_position_and_returns_close_auto(
                trading_df,
                execution_policy=self.execution_policy,
            )

        if risk_cfg.enabled:
            processed_df = apply_risk_control(
                processed_df,
                allow_intraday=bool(self.execution_policy.allow_intraday),
                execution_policy=self.execution_policy,
                enable_nv=risk_cfg.enable_nv,
                enable_dd=risk_cfg.enable_dd,
                warn_dd=risk_cfg.warn_dd,
                danger_dd=risk_cfg.danger_dd,
                lock_dd=risk_cfg.lock_dd,
                nv_warn=risk_cfg.nv_warn,
                nv_danger=risk_cfg.nv_danger,
                nv_clear=risk_cfg.nv_clear,
                nv_ratios=risk_cfg.nv_ratios,
                dd_ratios=risk_cfg.dd_ratios,
            )

        return self._build_assess_weight_map_from_daily_df(processed_df)

    def _build_assess_weight_map_from_daily_df(self, daily_df: object) -> dict[pd.Timestamp, float]:
        if not isinstance(daily_df, pd.DataFrame) or daily_df.empty:
            return {}
        if "trade_date" not in daily_df.columns:
            return {}
        if "final_position_ratio" in daily_df.columns:
            weights = pd.to_numeric(daily_df["final_position_ratio"], errors="coerce").fillna(1.0)
        elif "utilization_rate" in daily_df.columns:
            weights = pd.to_numeric(daily_df["utilization_rate"], errors="coerce").fillna(1.0)
        else:
            weights = pd.Series(1.0, index=daily_df.index, dtype="float64")
        trade_dates = pd.to_datetime(daily_df["trade_date"], errors="raise").dt.normalize()
        weights = weights.clip(lower=0.0)
        return {d: float(w) for d, w in zip(trade_dates.tolist(), weights.tolist())}

    def _empty_assess_summary_df(self, *, assess_stock_count: int) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "评估股票数": int(assess_stock_count),
                    "交易笔数": 0,
                    "未加权交易笔数": 0,
                    "收益率为正的交易笔数": 0,
                    "收益率为负的交易笔数": 0,
                    "收益率为0的交易笔数": 0,
                    "未加权平均每笔收益率": 0.0,
                    "单笔平均收益率": 0.0,
                    "单笔平均收益率*交易笔数": 0.0,
                    "控仓加权交易权重": 0.0,
                }
            ]
        )

    def _load_assess_broker_fills(self) -> pd.DataFrame:
        fills_df = getattr(self.store.portfolio, "portfolio_fills_df", None)
        if isinstance(fills_df, pd.DataFrame):
            return fills_df.copy()

        fills_path = Path(self.cfg.paths.net_value_unique_date) / "portfolio_fills.csv"
        if not fills_path.exists():
            return pd.DataFrame()
        if fills_path.stat().st_size <= 0:
            return pd.DataFrame()
        try:
            return pd.read_csv(fills_path)
        except pd.errors.EmptyDataError:
            return pd.DataFrame()

    def _build_assess_trades_from_broker_fills(self, fills_df: pd.DataFrame) -> pd.DataFrame:
        if fills_df is None or fills_df.empty:
            return pd.DataFrame(columns=["stock_code", "买入日", "卖出日", "盈亏"])

        required_cols = {"trade_date", "stock_code", "side", "qty", "price"}
        if not required_cols.issubset(fills_df.columns):
            missing = sorted(required_cols.difference(set(fills_df.columns)), key=str.casefold)
            raise DataValidationError(f"broker assess 缺少 fills 列: {missing}")

        norm = fills_df.copy()
        norm["trade_date"] = pd.to_datetime(norm["trade_date"], errors="raise").dt.normalize()
        norm["stock_code"] = norm["stock_code"].astype(str).str.strip()
        norm["side"] = norm["side"].astype(str).str.strip().str.lower()
        norm["qty"] = pd.to_numeric(norm["qty"], errors="coerce").fillna(0.0)
        norm["price"] = pd.to_numeric(norm["price"], errors="coerce").fillna(0.0)
        norm = norm.loc[
            norm["stock_code"].ne("")
            & norm["side"].isin(["buy", "sell"])
            & (norm["qty"] > 0)
            & (norm["price"] > 0)
        ].copy()
        if norm.empty:
            return pd.DataFrame(columns=["stock_code", "买入日", "卖出日", "盈亏"])

        norm = norm.reset_index(drop=True)
        norm["_seq"] = pd.Series(range(len(norm)), index=norm.index, dtype="int64")
        if "order_id" in norm.columns:
            order_num = norm["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
            norm["_order_num"] = pd.to_numeric(order_num, errors="coerce")
        else:
            norm["_order_num"] = pd.Series(float("nan"), index=norm.index, dtype="float64")

        trades: list[dict[str, object]] = []
        qty_eps = 1e-8
        for stock_code, grp in sorted(norm.groupby("stock_code", sort=False), key=lambda kv: str(kv[0]).casefold()):
            grp = grp.sort_values(["trade_date", "_order_num", "_seq"], kind="mergesort").reset_index(drop=True)
            open_qty = 0.0
            open_cost_notional = 0.0
            cycle_buy_notional = 0.0
            cycle_sell_notional = 0.0
            cycle_entry_date: pd.Timestamp | None = None

            for row in grp.itertuples(index=False):
                side = str(getattr(row, "side")).strip().lower()
                qty = float(getattr(row, "qty"))
                price = float(getattr(row, "price"))
                trade_date = pd.Timestamp(getattr(row, "trade_date")).normalize()
                if qty <= qty_eps or price <= qty_eps:
                    continue

                if side == "buy":
                    if open_qty <= qty_eps:
                        cycle_entry_date = trade_date
                        cycle_buy_notional = 0.0
                        cycle_sell_notional = 0.0
                    open_qty += qty
                    buy_notional = qty * price
                    open_cost_notional += buy_notional
                    cycle_buy_notional += buy_notional
                    continue

                if side != "sell" or open_qty <= qty_eps:
                    continue
                sell_qty = qty if qty <= open_qty else open_qty
                if sell_qty <= qty_eps:
                    continue
                avg_cost = (open_cost_notional / open_qty) if open_qty > qty_eps else 0.0
                close_buy_notional = avg_cost * sell_qty
                close_sell_notional = sell_qty * price

                open_qty -= sell_qty
                open_cost_notional -= close_buy_notional
                cycle_sell_notional += close_sell_notional
                if open_cost_notional < qty_eps:
                    open_cost_notional = 0.0
                if open_qty <= qty_eps:
                    open_qty = 0.0
                    if cycle_entry_date is not None and cycle_buy_notional > qty_eps:
                        trade_return = cycle_sell_notional / cycle_buy_notional - 1.0
                        trades.append(
                            {
                                "stock_code": str(stock_code),
                                "买入日": cycle_entry_date,
                                "卖出日": trade_date,
                                "盈亏": float(trade_return),
                            }
                        )
                    cycle_entry_date = None
                    cycle_buy_notional = 0.0
                    cycle_sell_notional = 0.0

            if open_qty > qty_eps:
                last_trade_date = pd.Timestamp(grp["trade_date"].iloc[-1]).normalize()
                if cycle_entry_date is not None and cycle_buy_notional > qty_eps:
                    # 对未平仓剩余头寸按成本价估算强平，避免直接丢弃交易导致评估偏差。
                    forced_sell_notional = cycle_sell_notional + open_cost_notional
                    trade_return = forced_sell_notional / cycle_buy_notional - 1.0
                    trades.append(
                        {
                            "stock_code": str(stock_code),
                            "买入日": cycle_entry_date,
                            "卖出日": last_trade_date,
                            "盈亏": float(trade_return),
                        }
                    )
                log_warn(
                    f"assess broker: 存在未平仓成交，按成本价估算强平 stock_code={stock_code} qty={open_qty:.4f}",
                    self.logger,
                )

        if not trades:
            return pd.DataFrame(columns=["stock_code", "买入日", "卖出日", "盈亏"])
        out = pd.DataFrame(trades)
        out["买入日"] = pd.to_datetime(out["买入日"], errors="raise").dt.normalize()
        out["卖出日"] = pd.to_datetime(out["卖出日"], errors="raise").dt.normalize()
        out["盈亏"] = pd.to_numeric(out["盈亏"], errors="coerce").fillna(0.0)
        out = out.sort_values(["买入日", "stock_code", "卖出日"], kind="mergesort").reset_index(drop=True)
        return out

    def _build_assess_summary_from_broker(
        self,
        *,
        merged_df: pd.DataFrame | None,
        assess_stock_count: int,
    ) -> pd.DataFrame:
        fills_df = self._load_assess_broker_fills()
        trades_df = self._build_assess_trades_from_broker_fills(fills_df)
        if trades_df.empty:
            return self._empty_assess_summary_df(assess_stock_count=assess_stock_count)

        eps = 1e-8
        returns = pd.to_numeric(trades_df["盈亏"], errors="coerce").fillna(0.0)
        unweighted_trade_cnt = int(len(returns))
        unweighted_sum = float(returns.sum())

        weight_df = merged_df
        if isinstance(weight_df, pd.DataFrame) and (not weight_df.empty):
            try:
                risk_cfg = get_strategy_risk_config()
            except Exception:
                risk_cfg = None
            if risk_cfg is not None and bool(getattr(risk_cfg, "enabled", False)):
                if "net_value" in weight_df.columns:
                    net_value = pd.to_numeric(weight_df["net_value"], errors="coerce")
                elif "sum_net_value" in weight_df.columns:
                    net_value = pd.to_numeric(weight_df["sum_net_value"], errors="coerce")
                elif "equity" in weight_df.columns:
                    init_capital = float(getattr(self.cfg.portfolio, "initial_capital", 1.0) or 1.0)
                    if init_capital > 0:
                        net_value = pd.to_numeric(weight_df["equity"], errors="coerce") / init_capital
                    else:
                        net_value = pd.Series(1.0, index=weight_df.index, dtype="float64")
                else:
                    net_value = None

                if isinstance(net_value, pd.Series) and (not net_value.empty):
                    net_value = net_value.ffill().fillna(1.0)
                    peak = net_value.cummax()
                    peak = peak.where(peak > 0, 1.0)
                    drawdown = (net_value / peak - 1.0).fillna(0.0)

                    try:
                        nv_ratios = tuple(float(x) for x in tuple(getattr(risk_cfg, "nv_ratios", (1.0, 0.8, 0.5, 0.3))))
                    except Exception:
                        nv_ratios = (1.0, 0.8, 0.5, 0.3)
                    if len(nv_ratios) != 4:
                        nv_ratios = (1.0, 0.8, 0.5, 0.3)
                    try:
                        dd_ratios = tuple(float(x) for x in tuple(getattr(risk_cfg, "dd_ratios", (1.0, 0.8, 0.5, 0.3))))
                    except Exception:
                        dd_ratios = (1.0, 0.8, 0.5, 0.3)
                    if len(dd_ratios) != 4:
                        dd_ratios = (1.0, 0.8, 0.5, 0.3)

                    nv_warn = float(getattr(risk_cfg, "nv_warn", 0.9))
                    nv_danger = float(getattr(risk_cfg, "nv_danger", 0.8))
                    nv_clear = float(getattr(risk_cfg, "nv_clear", 0.5))
                    warn_dd = float(getattr(risk_cfg, "warn_dd", -0.10))
                    danger_dd = float(getattr(risk_cfg, "danger_dd", -0.20))
                    lock_dd = float(getattr(risk_cfg, "lock_dd", -0.30))

                    final_ratios: list[float] = []
                    for nv, dd in zip(net_value.tolist(), drawdown.tolist()):
                        if float(nv) < nv_clear:
                            nv_ratio = nv_ratios[3]
                        elif float(nv) < nv_danger:
                            nv_ratio = nv_ratios[2]
                        elif float(nv) < nv_warn:
                            nv_ratio = nv_ratios[1]
                        else:
                            nv_ratio = nv_ratios[0]

                        if float(dd) <= lock_dd:
                            dd_ratio = dd_ratios[3]
                        elif float(dd) <= danger_dd:
                            dd_ratio = dd_ratios[2]
                        elif float(dd) <= warn_dd:
                            dd_ratio = dd_ratios[1]
                        else:
                            dd_ratio = dd_ratios[0]
                        final_ratios.append(float(min(nv_ratio, dd_ratio)))

                    weight_df = weight_df.copy()
                    weight_df["final_position_ratio"] = pd.Series(final_ratios, index=weight_df.index, dtype="float64")

        weight_map = self._build_assess_weight_map_from_daily_df(weight_df)
        buy_dates = pd.to_datetime(trades_df["买入日"], errors="coerce").dt.normalize()
        weights = pd.to_numeric(buy_dates.map(weight_map), errors="coerce").fillna(1.0).clip(lower=0.0)
        effective = weights > eps

        trade_cnt = 0
        pos_cnt = 0
        neg_cnt = 0
        zero_cnt = 0
        weighted_sum = 0.0
        weight_sum = 0.0
        if bool(effective.any()):
            eff_returns = returns.loc[effective]
            eff_weights = weights.loc[effective]
            weighted_returns = eff_returns * eff_weights
            trade_cnt = int(len(eff_returns))
            pos_cnt = int((weighted_returns > eps).sum())
            neg_cnt = int((weighted_returns < -eps).sum())
            zero_cnt = int((weighted_returns.abs() <= eps).sum())
            weighted_sum = float(weighted_returns.sum())
            weight_sum = float(eff_weights.sum())

        unweighted_avg_trade_return = (unweighted_sum / unweighted_trade_cnt) if unweighted_trade_cnt > 0 else 0.0
        avg_trade_return = (weighted_sum / weight_sum) if weight_sum > 0 else 0.0
        trade_mul = avg_trade_return * trade_cnt
        row = {
            "评估股票数": int(assess_stock_count),
            "交易笔数": int(trade_cnt),
            "未加权交易笔数": int(unweighted_trade_cnt),
            "收益率为正的交易笔数": int(pos_cnt),
            "收益率为负的交易笔数": int(neg_cnt),
            "收益率为0的交易笔数": int(zero_cnt),
            "未加权平均每笔收益率": float(unweighted_avg_trade_return),
            "单笔平均收益率": float(avg_trade_return),
            "单笔平均收益率*交易笔数": float(trade_mul),
            "控仓加权交易权重": float(weight_sum),
        }
        return pd.DataFrame([row])

    def _build_assess_summary_from_segments(
        self,
        trading_dfs: dict[str, pd.DataFrame],
        *,
        assess_stock_count: int,
    ) -> pd.DataFrame:
        if not trading_dfs:
            return self._empty_assess_summary_df(assess_stock_count=assess_stock_count)

        eps = 1e-8
        trade_cnt = 0
        pos_cnt = 0
        neg_cnt = 0
        zero_cnt = 0
        weighted_sum = 0.0
        weight_sum = 0.0
        unweighted_trade_cnt = 0
        unweighted_sum = 0.0

        for _, trading_df in sorted(trading_dfs.items(), key=lambda kv: str(kv[0]).casefold()):
            if trading_df is None or trading_df.empty:
                continue
            trades_df = build_trades_from_signals(
                trading_df,
                execution_policy=self.execution_policy,
            )
            if trades_df is None or trades_df.empty:
                continue

            returns = pd.to_numeric(trades_df["盈亏"], errors="coerce").fillna(0.0)
            unweighted_trade_cnt += int(len(returns))
            unweighted_sum += float(returns.sum())
            weight_map = self._build_assess_weight_map(trading_df)
            buy_dates = pd.to_datetime(trades_df["买入日"], errors="coerce").dt.normalize()
            weights = pd.to_numeric(buy_dates.map(weight_map), errors="coerce").fillna(1.0).clip(lower=0.0)

            effective = weights > eps
            if not bool(effective.any()):
                continue

            eff_returns = returns.loc[effective]
            eff_weights = weights.loc[effective]
            weighted_returns = eff_returns * eff_weights
            trade_cnt += int(len(eff_returns))
            pos_cnt += int((weighted_returns > eps).sum())
            neg_cnt += int((weighted_returns < -eps).sum())
            zero_cnt += int((weighted_returns.abs() <= eps).sum())
            weighted_sum += float(weighted_returns.sum())
            weight_sum += float(eff_weights.sum())

        unweighted_avg_trade_return = (unweighted_sum / unweighted_trade_cnt) if unweighted_trade_cnt > 0 else 0.0
        avg_trade_return = (weighted_sum / weight_sum) if weight_sum > 0 else 0.0
        trade_mul = avg_trade_return * trade_cnt
        row = {
            "评估股票数": int(assess_stock_count),
            "交易笔数": int(trade_cnt),
            "未加权交易笔数": int(unweighted_trade_cnt),
            "收益率为正的交易笔数": int(pos_cnt),
            "收益率为负的交易笔数": int(neg_cnt),
            "收益率为0的交易笔数": int(zero_cnt),
            "未加权平均每笔收益率": float(unweighted_avg_trade_return),
            "单笔平均收益率": float(avg_trade_return),
            "单笔平均收益率*交易笔数": float(trade_mul),
            "控仓加权交易权重": float(weight_sum),
        }
        return pd.DataFrame([row])

    def _run_single_mode(self) -> Optional[pd.DataFrame]:
        stock_code = self.cfg.backtest.default_stock_code
        payload = backtest_one_stock(
            stock_code,
            self.start_time,
            self.end_time,
            self.trade_func,
            compute_metrics=True,
            return_payload=True,
            execution_policy=self.execution_policy,
        )
        if payload is None or not isinstance(payload, dict):
            return None
        equity_curve = payload.get("equity_curve")
        if not isinstance(equity_curve, pd.DataFrame) or equity_curve.empty:
            return None
        if "equity" not in equity_curve.columns:
            raise DataValidationError("single 模式缺少 equity_curve.equity，无法生成净值曲线。")

        if "trade_date" in equity_curve.columns:
            trade_date = pd.to_datetime(equity_curve["trade_date"], errors="raise").dt.normalize()
        elif isinstance(equity_curve.index, pd.DatetimeIndex):
            trade_date = pd.to_datetime(equity_curve.index, errors="raise").normalize()
        else:
            raise DataValidationError("single 模式 equity_curve 缺少 trade_date（列或 DatetimeIndex）。")

        out = pd.DataFrame(
            {
                "trade_date": trade_date,
                "sum_net_value": pd.to_numeric(equity_curve["equity"], errors="raise").to_numpy(dtype="float64"),
            }
        )
        if bool(self.cfg.run.plot_net_value):
            self._plot_single_stock_outputs(
                stock_code=str(stock_code),
                equity_curve=equity_curve,
                price_df=payload.get("price_df"),
            )
        return out

    def _plot_single_stock_outputs(
        self,
        *,
        stock_code: str,
        equity_curve: pd.DataFrame,
        price_df: object,
    ) -> None:
        # 1) Net-value curve
        if "equity" in equity_curve.columns:
            if "trade_date" in equity_curve.columns:
                trade_dates = pd.to_datetime(equity_curve["trade_date"], errors="raise").dt.normalize()
            elif isinstance(equity_curve.index, pd.DatetimeIndex):
                trade_dates = pd.to_datetime(equity_curve.index, errors="raise").normalize()
            else:
                trade_dates = None
            if trade_dates is not None:
                nv_df = pd.DataFrame(
                    {
                        "trade_date": trade_dates,
                        "sum_net_value": pd.to_numeric(equity_curve["equity"], errors="raise").to_numpy(dtype="float64"),
                    }
                )
                if not nv_df.empty:
                    plot_net_value(nv_df)

        # 2) Buy/Sell signal chart
        if not isinstance(price_df, pd.DataFrame) or price_df.empty:
            return
        if not {"trade_date", "close", "direction"}.issubset(price_df.columns):
            return
        try:
            import plotly.graph_objects as go
        except Exception as e:
            log_warn(f"single 信号图绘制失败：plotly 不可用 ({e})", self.logger)
            return

        sig_df = price_df.copy()
        sig_df["trade_date"] = pd.to_datetime(sig_df["trade_date"], errors="raise").dt.normalize()
        sig_df = sig_df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        sig_df["close"] = pd.to_numeric(sig_df["close"], errors="coerce")
        sig_df["direction"] = sig_df["direction"].astype(str).str.strip().str.lower()

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=sig_df["trade_date"],
                y=sig_df["close"],
                mode="lines",
                name="close",
                line={"width": 1.5},
            )
        )

        buy_mask = sig_df["direction"] == "buy"
        if bool(buy_mask.any()):
            fig.add_trace(
                go.Scatter(
                    x=sig_df.loc[buy_mask, "trade_date"],
                    y=sig_df.loc[buy_mask, "close"],
                    mode="markers",
                    name="buy",
                    marker={"symbol": "triangle-up", "size": 9, "color": "green"},
                )
            )
        sell_mask = sig_df["direction"] == "sell"
        if bool(sell_mask.any()):
            fig.add_trace(
                go.Scatter(
                    x=sig_df.loc[sell_mask, "trade_date"],
                    y=sig_df.loc[sell_mask, "close"],
                    mode="markers",
                    name="sell",
                    marker={"symbol": "triangle-down", "size": 9, "color": "red"},
                )
            )

        fig.update_layout(
            title=f"{stock_code} 买卖点信号",
            xaxis_title="trade_date",
            yaxis_title="close",
            template="plotly",
            hovermode="x unified",
        )
        fig.show()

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

        if not (pos_cnt or neg_cnt or zero_cnt):
            return
        log_metric("trade_positive", logger=self.logger, count=int(pos_cnt))
        log_metric("trade_negative", logger=self.logger, count=int(neg_cnt))
        log_metric("trade_zero", logger=self.logger, count=int(zero_cnt))
        denom = pos_cnt + neg_cnt
        if denom:
            win_rate = pos_cnt / denom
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
                execution_policy=self.execution_policy,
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
    logger=None,
    run_id: str | None = None,
) -> Optional[pd.DataFrame]:
    runner = PortfolioBacktestRunner(
        start_time=start_time,
        end_time=end_time,
        trade_func=trade_func,
        store=store,
        logger=logger,
        run_id=run_id,
    )
    return runner.run()
