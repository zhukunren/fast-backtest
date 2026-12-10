"""
Single-stock run mode.
"""

from __future__ import annotations

import pandas as pd

from backtest.result import SinglePayload
from backtest.runners.one_stock import backtest_one_stock
from core.exceptions import DataValidationError
from core.frames.invariants import ensure_trade_date_normalized
from strategies.protocol import SingleSignalStrategyLike, StrategyPlan


def compute_single_stock(
    *,
    cfg,
    spec,
    start_time: str,
    end_time: str,
    strategy: SingleSignalStrategyLike | None = None,
    strategy_plan: StrategyPlan | None = None,
    execution_policy,
    include_artifact_details: bool = False,
) -> SinglePayload:
    stock_code = cfg.backtest.default_stock_code
    payload = backtest_one_stock(
        stock_code,
        start_time,
        end_time,
        strategy=strategy,
        strategy_plan=strategy_plan,
        compute_metrics=True,
        return_payload=True,
        execution_policy=execution_policy,
        strategy_module_name=str(cfg.strategy.module),
        cfg=cfg,
        spec=spec,
        write_outputs=False,
    )
    if payload is None or not isinstance(payload, dict):
        return SinglePayload(frame=None)

    equity_curve = payload.get("equity_curve")
    if not isinstance(equity_curve, pd.DataFrame) or equity_curve.empty:
        return SinglePayload(frame=None)
    if "equity" not in equity_curve.columns:
        raise DataValidationError("single 模式缺少 equity_curve.equity，无法生成净值曲线。")

    if "trade_date" in equity_curve.columns:
        trade_date = ensure_trade_date_normalized(equity_curve, col="trade_date")["trade_date"]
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
    trades_df = payload.get("trades_df")
    price_df = payload.get("price_df")
    if include_artifact_details and isinstance(price_df, pd.DataFrame):
        # Preserve the explicit-symbol trade export, separately from the metrics
        # evaluator's stock_code=None convention. Publication reuses this frame.
        from backtest.metrics.engine_metrics_trade_ops import build_trades_from_signals

        trades_df = build_trades_from_signals(
            price_df, stock_code=stock_code, execution_policy=execution_policy, cfg=cfg
        )
    return SinglePayload(frame=out, signal_df=payload.get("signal_df"), price_df=price_df, trades_df=trades_df)
