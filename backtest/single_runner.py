"""
Single-stock run mode.
"""
from __future__ import annotations

import pandas as pd

from core.exceptions import DataValidationError
from core.logging_utils import log_warn
from core.plotly_renderer import show_plotly_figure
from core.strategy_protocol import StrategyLike, TradeFunction

from .engine import backtest_one_stock


def run_single_stock(
    *,
    cfg,
    spec,
    start_time: str,
    end_time: str,
    trade_func: TradeFunction,
    strategy: StrategyLike | None = None,
    execution_policy,
    logger=None,
) -> pd.DataFrame | None:
    stock_code = cfg.backtest.default_stock_code
    payload = backtest_one_stock(
        stock_code,
        start_time,
        end_time,
        trade_func,
        strategy=strategy,
        compute_metrics=True,
        return_payload=True,
        execution_policy=execution_policy,
        strategy_module_name=str(cfg.strategy.module),
        cfg=cfg,
        spec=spec,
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
    if bool(cfg.run.plot_net_value):
        _plot_single_stock_outputs(
            stock_code=str(stock_code),
            equity_curve=equity_curve,
            price_df=payload.get("price_df"),
            logger=logger,
        )
    return out


def _plot_single_stock_outputs(
    *,
    stock_code: str,
    equity_curve: pd.DataFrame,
    price_df: object,
    logger=None,
) -> None:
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
                from .netvalue.plot import plot_net_value

                plot_net_value(nv_df)

    if not isinstance(price_df, pd.DataFrame) or price_df.empty:
        return
    if not {"trade_date", "close", "direction"}.issubset(price_df.columns):
        return
    try:
        import plotly.graph_objects as go
    except Exception as e:
        log_warn(f"single 信号图绘制失败：plotly 不可用 ({e})", logger)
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
    show_plotly_figure(fig)

