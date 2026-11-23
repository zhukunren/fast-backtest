"""
Assess mode calculations.
"""

from __future__ import annotations

from typing import Literal

import pandas as pd

from core.exceptions import DataValidationError
from core.invariants import ensure_trade_date_normalized

from ..context import BacktestContext
from ..netvalue.positions import add_position_and_returns_cash, add_position_and_returns_close_auto
from ..risk_control import apply_risk_control
from . import assess_broker_projection as _assess_broker_projection
from .trade_segment_summary import (
    build_trade_segments_from_processed_df,
    build_trade_segments_summary_df,
    empty_trade_segments_df,
)

build_assess_trades_from_broker_fills = _assess_broker_projection.build_assess_trades_from_broker_fills
build_actual_trade_segments_from_broker = _assess_broker_projection.build_actual_trade_segments_from_broker
load_assess_broker_fills = _assess_broker_projection.load_assess_broker_fills


def _assess_nv_ratio(
    value: float, *, enabled: bool, warn: float, danger: float, clear: float, ratios: tuple[float, float, float, float]
) -> float:
    if not enabled:
        return 1.0
    if value < clear:
        return ratios[3]
    if value < danger:
        return ratios[2]
    if value < warn:
        return ratios[1]
    return ratios[0]


def _needs_broker_weight_rebuild(weight_df: object, risk_cfg: object) -> bool:
    return (
        isinstance(weight_df, pd.DataFrame)
        and not weight_df.empty
        and bool(getattr(risk_cfg, "enabled", False))
        and "final_position_ratio" not in weight_df.columns
    )


def _slot_initial_capital(ctx: BacktestContext) -> float:
    slots = int(ctx.spec.portfolio_num_j) * int(ctx.spec.portfolio_num_i)
    total = float(getattr(ctx.cfg.portfolio, "initial_capital", 1.0) or 1.0)
    if slots <= 0:
        slots = 1
    return total / slots


def build_assess_weight_map_from_daily_df(
    daily_df: object, *, entry_dates: pd.Series | None = None
) -> dict[pd.Timestamp, float]:
    """Map an entry date to the risk cap in force before that day's executions."""
    if not isinstance(daily_df, pd.DataFrame) or not {"trade_date", "final_position_ratio"}.issubset(daily_df):
        return {}
    columns = ["trade_date", "final_position_ratio"]
    if "opening_risk_cap" in daily_df:
        columns.append("opening_risk_cap")
    daily = ensure_trade_date_normalized(daily_df[columns])
    daily = daily.drop_duplicates("trade_date", keep="last").set_index("trade_date").sort_index(kind="mergesort")
    caps = pd.to_numeric(daily["final_position_ratio"], errors="coerce").clip(lower=0.0)
    if entry_dates is not None:
        dates = caps.index.union(pd.DatetimeIndex(entry_dates.dropna().unique())).sort_values()
        caps = caps.reindex(dates)
    # One state per session, including days with multiple slot rows. The close is observable on later dates.
    entry_caps = caps.ffill().shift(fill_value=1.0).fillna(1.0)
    if "opening_risk_cap" in daily:
        opening_caps = pd.to_numeric(daily["opening_risk_cap"], errors="coerce").reindex(entry_caps.index)
        entry_caps = opening_caps.clip(lower=0.0).fillna(entry_caps)
    return entry_caps.to_dict()


def _entry_risk_weights(trades: pd.DataFrame, daily_df: pd.DataFrame | None) -> pd.Series:
    if daily_df is None:
        return pd.Series(1.0, index=trades.index, dtype="float64")
    buy_dates = pd.to_datetime(trades["买入日"], errors="raise").dt.normalize()
    entry_caps = build_assess_weight_map_from_daily_df(daily_df, entry_dates=buy_dates)
    return buy_dates.map(entry_caps).fillna(1.0)


def _build_assess_daily_df(
    ctx: BacktestContext, trading_df: pd.DataFrame, *, accounting_mode: Literal["close", "cash"], quote_store=None
) -> pd.DataFrame:
    if accounting_mode == "cash":
        return add_position_and_returns_cash(
            trading_df,
            initial_capital=_slot_initial_capital(ctx),
            portfolio_initial_capital=float(getattr(ctx.cfg.portfolio, "initial_capital", 1.0) or 1.0),
            execution_policy=ctx.execution_policy,
            cfg=ctx.cfg,
            quote_store=quote_store,
        )
    if accounting_mode == "close":
        return add_position_and_returns_close_auto(
            trading_df, execution_policy=ctx.execution_policy, cfg=ctx.cfg, runtime=ctx.net_value_runtime
        )
    raise DataValidationError(f"unsupported assess accounting mode: {accounting_mode!r}")


def _apply_assess_risk_control(
    ctx: BacktestContext, processed_df: pd.DataFrame, *, accounting_mode: Literal["close", "cash"]
) -> pd.DataFrame | None:
    risk_cfg = ctx.risk_cfg
    if risk_cfg is None:
        raise DataValidationError("build_assess_weight_map 需要显式 risk_cfg（ctx.risk_cfg）。")
    if not bool(getattr(risk_cfg, "enabled", False)):
        return None

    return apply_risk_control(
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
        daily_return_scope="portfolio" if accounting_mode == "cash" else "invested",
    )


def _summarize_assess_trades(
    trades: pd.DataFrame, weights: pd.Series, *, assess_stock_count: int, ledger: bool
) -> pd.DataFrame:
    returns = pd.to_numeric(trades["盈亏"], errors="coerce").fillna(0.0)
    weights = weights.where(weights > 1e-8, 0.0)
    # Ledger cycles already contain fills. Only hypothetical signal segments can be excluded by the entry cap.
    counted = returns if ledger else returns[weights > 0]
    wins = int((counted > 1e-8).sum())
    weight_sum = float(weights.sum())
    avg_return = float((returns * weights).sum() / weight_sum) if weight_sum else 0.0
    per_stock = pd.Series(dtype="float64")
    if "stock_code" in trades:
        codes = trades["stock_code"].astype("string").str.strip()
        codes = codes.mask(codes.eq("") | codes.str.lower().eq("nan"))
        per_stock = returns.groupby(codes, sort=False).mean()
    return pd.DataFrame(
        [
            {
                "评估股票数": int(assess_stock_count),
                "交易股票数": len(per_stock),
                "交易笔数": len(counted),
                "未加权交易笔数": len(returns),
                "收益率为正的交易笔数": wins,
                "收益率为负的交易笔数": int((counted < -1e-8).sum()),
                "收益率为0的交易笔数": int((counted.abs() <= 1e-8).sum()),
                "胜率": wins / len(counted) if len(counted) else 0.0,
                "未加权平均每笔收益率": float(returns.mean()) if len(returns) else 0.0,
                "按股票等权平均单笔收益率": float(per_stock.mean()) if len(per_stock) else 0.0,
                "单笔平均收益率": avg_return,
                "单笔平均收益率*交易笔数": avg_return * len(counted),
                "控仓加权交易权重": weight_sum,
            }
        ]
    )


def _merge_summary_columns(base_df: pd.DataFrame, extra_df: pd.DataFrame) -> pd.DataFrame:
    if base_df is None or base_df.empty:
        return extra_df.copy() if isinstance(extra_df, pd.DataFrame) else pd.DataFrame()
    if extra_df is None or extra_df.empty:
        return base_df

    out = base_df.copy()
    extra_row = extra_df.iloc[0]
    for col in extra_df.columns:
        out[col] = extra_row[col]
    return out


def build_assess_trades_from_processed_df(processed_df: pd.DataFrame) -> pd.DataFrame:
    return build_trade_segments_from_processed_df(processed_df)


def empty_assess_summary_df(*, assess_stock_count: int) -> pd.DataFrame:
    return _summarize_assess_trades(
        empty_trade_segments_df(), pd.Series(dtype="float64"), assess_stock_count=assess_stock_count, ledger=False
    )


def attach_topn_trade_segments_summary(summary_df: pd.DataFrame, topn_summary_df: pd.DataFrame | None) -> pd.DataFrame:
    return _merge_summary_columns(
        summary_df, topn_summary_df if isinstance(topn_summary_df, pd.DataFrame) else pd.DataFrame()
    )


def build_assess_summary_from_broker(
    ctx: BacktestContext,
    *,
    merged_df: pd.DataFrame | None,
    assess_stock_count: int,
    fills_df: pd.DataFrame | None = None,
    risk_fills_df: pd.DataFrame | None = None,
    trades_df: pd.DataFrame | None = None,
) -> pd.DataFrame:
    if fills_df is None:
        raise DataValidationError("broker assess 需要显式 fills_df。")
    if trades_df is not None and not isinstance(trades_df, pd.DataFrame):
        raise DataValidationError("broker assess trades_df 必须是 DataFrame。")
    if trades_df is None:
        trades_df = build_assess_trades_from_broker_fills(fills_df, risk_fills_df=risk_fills_df, logger=ctx.logger)
    if trades_df.empty:
        return empty_assess_summary_df(assess_stock_count=assess_stock_count)

    risk_cfg = ctx.risk_cfg
    if risk_cfg is None:
        raise DataValidationError("build_assess_summary_from_broker 需要显式 risk_cfg（ctx.risk_cfg）。")
    weight_df = merged_df if bool(getattr(risk_cfg, "enabled", False)) else None

    def _rebuild_weight_from_merged(df_in: pd.DataFrame) -> pd.DataFrame:
        if df_in.empty or "trade_date" not in df_in:
            return df_in
        enable_nv = bool(getattr(risk_cfg, "enable_nv", True))
        enable_dd = bool(getattr(risk_cfg, "enable_dd", True))
        if not (enable_nv or enable_dd):
            return df_in

        df_in = ensure_trade_date_normalized(df_in).sort_values("trade_date", kind="mergesort")
        df_in = df_in.drop_duplicates("trade_date", keep="last")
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
        peak = net_value.cummax().clip(lower=1.0)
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
            nv_ratio = _assess_nv_ratio(
                float(nv), enabled=enable_nv, warn=nv_warn, danger=nv_danger, clear=nv_clear, ratios=nv_ratios
            )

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

    if _needs_broker_weight_rebuild(weight_df, risk_cfg):
        # broker 路径优先使用运行期已产出的 final_position_ratio；仅在缺失时回退重建
        weight_df = _rebuild_weight_from_merged(weight_df)

    return _summarize_assess_trades(
        trades_df, _entry_risk_weights(trades_df, weight_df), assess_stock_count=assess_stock_count, ledger=True
    )


def build_actual_trade_segments_summary_from_broker(
    *,
    prefix: str = "实际交易段",
    fills_df: pd.DataFrame | None = None,
    risk_fills_df: pd.DataFrame | None = None,
    logger=None,
) -> pd.DataFrame:
    trades_df = build_actual_trade_segments_from_broker(fills_df=fills_df, risk_fills_df=risk_fills_df, logger=logger)
    return build_trade_segments_summary_df(trades_df, prefix=prefix)


def build_assess_summary_from_segments(
    ctx: BacktestContext,
    trading_dfs: dict[str, pd.DataFrame],
    *,
    assess_stock_count: int,
    accounting_mode: Literal["close", "cash"],
    quote_store=None,
) -> pd.DataFrame:
    all_trades: list[pd.DataFrame] = []

    for name, trading_df in sorted(trading_dfs.items(), key=lambda kv: str(kv[0]).casefold()):
        if trading_df is None or trading_df.empty:
            continue
        processed_df = _build_assess_daily_df(ctx, trading_df, accounting_mode=accounting_mode, quote_store=quote_store)
        trades_df = build_assess_trades_from_processed_df(processed_df)
        if trades_df is None or trades_df.empty:
            continue

        weight_df = _apply_assess_risk_control(ctx, processed_df, accounting_mode=accounting_mode)
        all_trades.append(trades_df.assign(entry_weight=_entry_risk_weights(trades_df, weight_df)))

    if not all_trades:
        return empty_assess_summary_df(assess_stock_count=assess_stock_count)
    trades = pd.concat(all_trades, ignore_index=True)
    return _summarize_assess_trades(trades, trades["entry_weight"], assess_stock_count=assess_stock_count, ledger=False)
