"""
Assess mode calculations.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from core.exceptions import DataValidationError
from core.logging_utils import log_warn

from ..context import BacktestContext
from ..engine_metrics import build_trades_from_signals
from ..netvalue.positions import add_position_and_returns_cash, add_position_and_returns_close_auto
from ..risk_control import apply_risk_control


def _slot_initial_capital(ctx: BacktestContext) -> float:
    slots = int(ctx.spec.portfolio_num_j) * int(ctx.spec.portfolio_num_i)
    total = float(getattr(ctx.cfg.portfolio, "initial_capital", 1.0) or 1.0)
    if slots <= 0:
        slots = 1
    return total / slots


def build_assess_weight_map_from_daily_df(daily_df: object) -> dict[pd.Timestamp, float]:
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


def build_assess_weight_map(ctx: BacktestContext, trading_df: pd.DataFrame) -> dict[pd.Timestamp, float]:
    risk_cfg = ctx.risk_cfg
    if risk_cfg is None:
        raise DataValidationError("build_assess_weight_map 需要显式 risk_cfg（ctx.risk_cfg）。")
    if str(getattr(ctx.cfg.portfolio, "engine", "legacy")).lower() == "slot":
        processed_df = add_position_and_returns_cash(
            trading_df,
            initial_capital=_slot_initial_capital(ctx),
            execution_policy=ctx.execution_policy,
            cfg=ctx.cfg,
        )
    else:
        processed_df = add_position_and_returns_close_auto(
            trading_df,
            execution_policy=ctx.execution_policy,
            cfg=ctx.cfg,
        )

    if bool(getattr(risk_cfg, "enabled", False)):
        processed_df = apply_risk_control(
            processed_df,
            allow_intraday=bool(ctx.execution_policy.allow_intraday),
            execution_policy=ctx.execution_policy,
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

    return build_assess_weight_map_from_daily_df(processed_df)


def empty_assess_summary_df(*, assess_stock_count: int) -> pd.DataFrame:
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


def load_assess_broker_fills(ctx: BacktestContext) -> pd.DataFrame:
    fills_df = getattr(ctx.store.portfolio, "portfolio_fills_df", None)
    if isinstance(fills_df, pd.DataFrame):
        return fills_df.copy()

    fills_path = Path(ctx.cfg.paths.net_value_unique_date) / "portfolio_fills.csv"
    if not fills_path.exists() or fills_path.stat().st_size <= 0:
        return pd.DataFrame()
    try:
        return pd.read_csv(fills_path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def build_assess_trades_from_broker_fills(fills_df: pd.DataFrame, *, logger=None) -> pd.DataFrame:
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
                logger,
            )

    if not trades:
        return pd.DataFrame(columns=["stock_code", "买入日", "卖出日", "盈亏"])
    out = pd.DataFrame(trades)
    out["买入日"] = pd.to_datetime(out["买入日"], errors="raise").dt.normalize()
    out["卖出日"] = pd.to_datetime(out["卖出日"], errors="raise").dt.normalize()
    out["盈亏"] = pd.to_numeric(out["盈亏"], errors="coerce").fillna(0.0)
    return out.sort_values(["买入日", "stock_code", "卖出日"], kind="mergesort").reset_index(drop=True)


def build_assess_summary_from_broker(
    ctx: BacktestContext,
    *,
    merged_df: pd.DataFrame | None,
    assess_stock_count: int,
) -> pd.DataFrame:
    fills_df = load_assess_broker_fills(ctx)
    trades_df = build_assess_trades_from_broker_fills(fills_df, logger=ctx.logger)
    if trades_df.empty:
        return empty_assess_summary_df(assess_stock_count=assess_stock_count)

    eps = 1e-8
    returns = pd.to_numeric(trades_df["盈亏"], errors="coerce").fillna(0.0)
    unweighted_trade_cnt = int(len(returns))
    unweighted_sum = float(returns.sum())

    risk_cfg = ctx.risk_cfg
    if risk_cfg is None:
        raise DataValidationError("build_assess_summary_from_broker 需要显式 risk_cfg（ctx.risk_cfg）。")
    weight_df = merged_df

    def _rebuild_weight_from_merged(df_in: pd.DataFrame) -> pd.DataFrame:
        if df_in is None or df_in.empty:
            return df_in
        enable_nv = bool(getattr(risk_cfg, "enable_nv", True))
        enable_dd = bool(getattr(risk_cfg, "enable_dd", True))
        if not (enable_nv or enable_dd):
            return df_in

        if "net_value" in df_in.columns:
            net_value = pd.to_numeric(df_in["net_value"], errors="coerce")
        elif "sum_net_value" in df_in.columns:
            net_value = pd.to_numeric(df_in["sum_net_value"], errors="coerce")
        elif "equity" in df_in.columns:
            init_capital = float(getattr(ctx.cfg.portfolio, "initial_capital", 1.0) or 1.0)
            net_value = pd.to_numeric(df_in["equity"], errors="coerce") / init_capital
        else:
            net_value = pd.Series(1.0, index=df_in.index, dtype="float64")

        net_value = net_value.ffill().fillna(1.0)
        peak = net_value.cummax().where(lambda x: x > 0, 1.0)
        drawdown = (net_value / peak - 1.0).fillna(0.0)

        nv_ratios = tuple(float(x) for x in tuple(getattr(risk_cfg, "nv_ratios", (1.0, 0.8, 0.5, 0.3))))
        dd_ratios = tuple(float(x) for x in tuple(getattr(risk_cfg, "dd_ratios", (1.0, 0.8, 0.5, 0.3))))
        nv_warn = float(getattr(risk_cfg, "nv_warn", 0.9))
        nv_danger = float(getattr(risk_cfg, "nv_danger", 0.8))
        nv_clear = float(getattr(risk_cfg, "nv_clear", 0.5))
        warn_dd = float(getattr(risk_cfg, "warn_dd", -0.10))
        danger_dd = float(getattr(risk_cfg, "danger_dd", -0.20))
        lock_dd = float(getattr(risk_cfg, "lock_dd", -0.30))

        final_ratios: list[float] = []
        for nv, dd in zip(net_value.tolist(), drawdown.tolist()):
            if enable_nv:
                if float(nv) < nv_clear:
                    nv_ratio = nv_ratios[3]
                elif float(nv) < nv_danger:
                    nv_ratio = nv_ratios[2]
                elif float(nv) < nv_warn:
                    nv_ratio = nv_ratios[1]
                else:
                    nv_ratio = nv_ratios[0]
            else:
                nv_ratio = 1.0

            if enable_dd:
                if float(dd) <= lock_dd:
                    dd_ratio = dd_ratios[3]
                elif float(dd) <= danger_dd:
                    dd_ratio = dd_ratios[2]
                elif float(dd) <= warn_dd:
                    dd_ratio = dd_ratios[1]
                else:
                    dd_ratio = dd_ratios[0]
            else:
                dd_ratio = 1.0

            final_ratios.append(float(min(nv_ratio, dd_ratio)))

        out_df = df_in.copy()
        out_df["final_position_ratio"] = pd.Series(final_ratios, index=out_df.index, dtype="float64")
        return out_df

    if (
        isinstance(weight_df, pd.DataFrame)
        and (not weight_df.empty)
        and bool(getattr(risk_cfg, "enabled", False))
    ):
        # broker 路径优先使用运行期已产出的 final_position_ratio；仅在缺失时回退重建
        if "final_position_ratio" not in weight_df.columns:
            weight_df = _rebuild_weight_from_merged(weight_df)

    weight_map = build_assess_weight_map_from_daily_df(weight_df)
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
    return pd.DataFrame(
        [
            {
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
        ]
    )


def build_assess_summary_from_segments(
    ctx: BacktestContext,
    trading_dfs: dict[str, pd.DataFrame],
    *,
    assess_stock_count: int,
) -> pd.DataFrame:
    if not trading_dfs:
        return empty_assess_summary_df(assess_stock_count=assess_stock_count)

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
            execution_policy=ctx.execution_policy,
        )
        if trades_df is None or trades_df.empty:
            continue

        returns = pd.to_numeric(trades_df["盈亏"], errors="coerce").fillna(0.0)
        unweighted_trade_cnt += int(len(returns))
        unweighted_sum += float(returns.sum())
        weight_map = build_assess_weight_map(ctx, trading_df)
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
    return pd.DataFrame(
        [
            {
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
        ]
    )


def build_assess_summary(
    ctx: BacktestContext,
    *,
    trading_dfs: dict[str, pd.DataFrame] | None,
    merged_df: pd.DataFrame | None,
    assess_stock_count: int,
) -> pd.DataFrame:
    if trading_dfs is not None:
        return build_assess_summary_from_segments(
            ctx,
            trading_dfs,
            assess_stock_count=assess_stock_count,
        )
    engine = str(getattr(ctx.cfg.portfolio, "engine", "legacy")).lower()
    if engine == "broker":
        return build_assess_summary_from_broker(
            ctx,
            merged_df=merged_df,
            assess_stock_count=assess_stock_count,
        )
    raise DataValidationError(
        "assess 模式要求存在可评估交易；"
        f"当前 portfolio.engine={engine!r} 未产出可用交易流水。"
    )
