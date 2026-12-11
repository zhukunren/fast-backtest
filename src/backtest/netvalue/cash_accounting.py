"""Project each slot's cash execution into positions, ledgers and net value."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from core.constants import COL_TRADE_DATE, DEFAULT_LOT_SIZE, SIGNAL_COL_DIRECTION
from core.exceptions import ConfigurationError
from core.frames.invariants import ensure_trade_date_normalized
from core.frames.normalizers import normalize_direction_series

from ..costs import get_tc, is_cost_enabled
from ..execution_semantics import build_position_requests, resolve_buy_timing
from .cost_helpers import (
    _build_frame_cost_summary,
    _require_portfolio_fraction,
    _resolve_slot_like_single_position_ratio,
)
from .quote_utils import numeric_quote_array, prepare_trade_frame, stock_code_array
from .result import PositionAccountingResult
from .slot_rebalance import CashReentryPoint, finish_cash_steps


def _apply_cash_accounting(
    *, shares_arr: np.ndarray, cash_arr: np.ndarray, close_arr: np.ndarray, initial_capital: float, receivables=None
) -> dict:
    marks = np.asarray(close_arr, dtype="float64")
    position_value_arr: NDArray[np.float64] = np.zeros(len(shares_arr), dtype="float64")
    held = shares_arr > 0
    if bool(held.any()):
        position_value_arr[held] = shares_arr[held] * marks[held]
    equity_arr = cash_arr + position_value_arr
    if receivables is not None:
        equity_arr += receivables
    try:
        initial_capital_value = float(initial_capital)
    except Exception:
        initial_capital_value = np.nan
    init_cap = initial_capital_value if np.isfinite(initial_capital_value) and initial_capital_value > 0 else np.nan
    daily_return: NDArray[np.float64] = np.zeros(len(equity_arr), dtype="float64")
    if len(equity_arr) > 0 and np.isfinite(init_cap):
        daily_return[0] = equity_arr[0] / init_cap - 1.0
    if len(equity_arr) > 1:
        prev = equity_arr[:-1]
        curr = equity_arr[1:]
        valid = prev != 0
        daily_return[1:][valid] = curr[valid] / prev[valid] - 1.0
    net_value = equity_arr / init_cap
    utilization_rate: NDArray[np.float64] = np.zeros(len(equity_arr), dtype="float64")
    np.divide(position_value_arr, equity_arr, out=utilization_rate, where=equity_arr != 0)
    return {
        "position_value_abs": position_value_arr,
        "equity": equity_arr,
        "daily_return": daily_return,
        "net_value": net_value,
        "utilization_rate": utilization_rate,
        "position": (shares_arr > 0).astype(int),
    }


def iter_position_cash_result(
    df: pd.DataFrame,
    *,
    initial_capital: float,
    portfolio_initial_capital: float | None = None,
    allow_intraday: bool | None = None,
    execution_policy=None,
    cfg=None,
    quote_store=None,
    synchronize: bool = False,
) -> Generator[CashReentryPoint, None, PositionAccountingResult]:
    """Calculate cash, positions, costs, and net value for one asset."""
    from .cash_lifecycle import iter_cash_execution
    from .cash_quotes import build_cash_quote_resolver

    if cfg is None:
        raise ConfigurationError("add_position_and_returns_cash 需要显式传入 cfg。")
    tc = get_tc(cfg)
    df = prepare_trade_frame(df, date_col=COL_TRADE_DATE)
    policy = execution_policy
    if policy is None:
        raise ConfigurationError("execution_policy 不能为空：请显式传入 execution_policy。")
    if allow_intraday is None:
        allow_intraday = bool(policy.allow_intraday)
    buy_timing = resolve_buy_timing(policy)
    max_single_position_pct = _require_portfolio_fraction(
        getattr(cfg.portfolio, "max_single_position_pct", 1.0), name="portfolio.max_single_position_pct"
    )
    max_single_position_ratio = _resolve_slot_like_single_position_ratio(
        initial_capital=float(initial_capital),
        portfolio_initial_capital=portfolio_initial_capital,
        max_single_position_pct=max_single_position_pct,
    )
    quote_resolver = build_cash_quote_resolver(
        quote_store, require_pre_close=bool(getattr(cfg.trade_constraints, "require_pre_close", False))
    )
    open_arr = numeric_quote_array(df, "open")
    close_arr = numeric_quote_array(df, "close")
    high_arr = numeric_quote_array(df, "high")
    low_arr = numeric_quote_array(df, "low")
    trade_dates = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
    trade_date_arr = trade_dates.dt.strftime("%Y-%m-%d").to_numpy(copy=False)
    stock_code_arr = stock_code_array(df)
    stock_name_arr = (
        df["stock_name"].fillna("").astype(str).str.strip().to_numpy(copy=False) if "stock_name" in df.columns else None
    )
    vol_arr = numeric_quote_array(df, "volume") if "volume" in df.columns else None
    pre_close_arr = numeric_quote_array(df, "pre_close") if "pre_close" in df.columns else None
    direction = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    df[SIGNAL_COL_DIRECTION] = direction
    entry, exit_, allow_intraday = build_position_requests(
        direction,
        buy_timing=buy_timing,
        sell_timing=str(getattr(policy, "sell_timing", "")),
        allow_intraday=allow_intraday,
        shift_t1_sell=bool(getattr(policy, "shift_t1_sell", False)),
    )
    lot_size = max(int(cfg.portfolio.lot_size or DEFAULT_LOT_SIZE), 1)
    cash_buffer_pct = float(getattr(cfg.portfolio, "cash_buffer_pct", 0.0) or 0.0)
    allow_partial_fill = bool(getattr(cfg.portfolio, "allow_partial_fill", True))
    cons = cfg.trade_constraints
    n = len(df)
    if n == 0:
        for column, values in {
            "mark_price": np.array([], dtype="float64"),
            "position": np.zeros(0, dtype=int),
            "shares": np.zeros(0, dtype=int),
            "buy_price": np.array([], dtype="float64"),
            "sell_price": np.array([], dtype="float64"),
            "cash": np.array([], dtype="float64"),
            "position_value_abs": np.array([], dtype="float64"),
            "position_value": np.array([], dtype="float64"),
            "equity": np.array([], dtype="float64"),
            "daily_return": np.array([], dtype="float64"),
            "net_value": np.array([], dtype="float64"),
            "utilization_rate": np.array([], dtype="float64"),
            "commission": np.array([], dtype="float64"),
            "stamp_tax": np.array([], dtype="float64"),
            "slippage_cost": np.array([], dtype="float64"),
            "total_cost": np.array([], dtype="float64"),
        }.items():
            df[column] = values
        return PositionAccountingResult(frame=df, orders_df=pd.DataFrame(), fills_df=pd.DataFrame())

    cost_enabled = is_cost_enabled(cfg)
    simulation_inputs: dict[str, Any] = dict(
        open_arr=open_arr,
        high_arr=high_arr,
        low_arr=low_arr,
        close_arr=close_arr,
        vol_arr=vol_arr,
        trade_date_arr=trade_date_arr,
        stock_code_arr=stock_code_arr,
        stock_name_arr=stock_name_arr,
        entry=entry,
        exit_=exit_,
        initial_capital=initial_capital,
        allow_intraday=allow_intraday,
        buy_timing=buy_timing,
        sell_timing=str(policy.sell_timing),
        lot_size=lot_size,
        cash_buffer_pct=cash_buffer_pct,
        allow_partial_fill=allow_partial_fill,
        cons=cons,
        cfg=cfg,
        tc=tc,
        max_single_position_ratio=max_single_position_ratio,
        quote_resolver=quote_resolver,
        quote_dates=trade_dates.to_numpy(dtype="datetime64[ns]", copy=False) if trade_dates.dt.tz is None else None,
        pre_close_arr=pre_close_arr,
        up_limit_arr=numeric_quote_array(df, "up_limit") if "up_limit" in df.columns else None,
        down_limit_arr=numeric_quote_array(df, "down_limit") if "down_limit" in df.columns else None,
    )
    sim = yield from iter_cash_execution(
        **simulation_inputs, cost_enabled=cost_enabled, collect_arrays=True, synchronize=synchronize
    )
    if quote_resolver is not None:
        for column, values in sim["quote_columns"].items():
            df[column] = values
        df["pre_close"] = sim["prev_close_arr"]
        df["up_limit"], df["down_limit"] = sim["up_limit_arr"], sim["down_limit_arr"]
        suppressed = sim.get("suppressed_signal_indices", ())
        if suppressed:
            direction_values = direction.to_numpy(dtype=object, copy=True)
            direction_values[list(suppressed)] = None
            df[SIGNAL_COL_DIRECTION] = direction_values
    mark_close_arr = sim["mark_price"]
    df["mark_price"] = mark_close_arr
    accounting = _apply_cash_accounting(
        shares_arr=sim["shares"],
        cash_arr=sim["cash"],
        close_arr=mark_close_arr,
        initial_capital=initial_capital,
        receivables=sim.get("cash_receivable"),
    )
    init_cap = float(initial_capital) if float(initial_capital) > 0 else np.nan
    df["position"] = accounting["position"]
    df["shares"] = sim["shares"]
    df["buy_price"] = sim["buy_price"]
    df["sell_price"] = sim["sell_price"]
    df["cash"] = sim["cash"]
    if "cash_receivable" in sim:
        df["cash_receivable"] = sim["cash_receivable"]
    df["position_value_abs"] = accounting["position_value_abs"]
    df["position_value"] = accounting["position_value_abs"] / init_cap
    df["equity"] = accounting["equity"]
    df["daily_return"] = accounting["daily_return"]
    df["net_value"] = accounting["net_value"]
    df["utilization_rate"] = accounting["utilization_rate"]
    if synchronize:
        for column in ("cash_transfer", "cash_rebalanced", "reentry_requested"):
            df[column] = sim[column]
        # Internal funding changes capital, not the strategy's investment return.
        previous_equity = df["equity"].shift(1, fill_value=init_cap) + df["cash_transfer"]
        df["daily_return"] = (df["equity"] / previous_equity.where(previous_equity.ne(0)) - 1.0).fillna(0.0)
    for column in ("commission", "stamp_tax", "slippage_cost", "total_cost", "trade_return"):
        df[column] = sim[column]
    slot_fills_df = pd.DataFrame(sim.get("fill_events", []))
    if not slot_fills_df.empty:
        slot_fills_df = ensure_trade_date_normalized(slot_fills_df, col="trade_date")
    slot_orders_df = pd.DataFrame(sim.get("order_events", []))
    if not slot_orders_df.empty:
        slot_orders_df = ensure_trade_date_normalized(slot_orders_df, col="trade_date")
    cost_summary = None
    if cost_enabled:
        pre_run = yield from iter_cash_execution(
            **simulation_inputs, cost_enabled=False, collect_arrays=False, synchronize=synchronize, stage=1
        )
        pre_nv = float(pre_run.get("final_equity", 0.0)) / init_cap if init_cap else np.nan
        cost_summary = _build_frame_cost_summary(
            df,
            buy_exec=pd.Series(~np.isnan(sim["buy_price"]), index=df.index),
            sell_exec=pd.Series(~np.isnan(sim["sell_price"]), index=df.index),
            pre_net_value=pre_nv,
        )
    return PositionAccountingResult(
        frame=df,
        cost_summary=cost_summary,
        orders_df=slot_orders_df,
        fills_df=slot_fills_df,
        corporate_actions=sim.get("corporate_actions", ()),
    )


def build_position_and_returns_cash_result(
    df: pd.DataFrame,
    *,
    initial_capital: float,
    portfolio_initial_capital: float | None = None,
    allow_intraday: bool | None = None,
    execution_policy=None,
    cfg=None,
    quote_store=None,
) -> PositionAccountingResult:
    return finish_cash_steps(
        iter_position_cash_result(
            df,
            initial_capital=initial_capital,
            portfolio_initial_capital=portfolio_initial_capital,
            allow_intraday=allow_intraday,
            execution_policy=execution_policy,
            cfg=cfg,
            quote_store=quote_store,
        )
    )


def add_position_and_returns_cash(
    df: pd.DataFrame,
    *,
    initial_capital: float,
    portfolio_initial_capital: float | None = None,
    allow_intraday: bool | None = None,
    execution_policy=None,
    cfg=None,
    quote_store=None,
) -> pd.DataFrame:
    return build_position_and_returns_cash_result(
        df,
        initial_capital=initial_capital,
        portfolio_initial_capital=portfolio_initial_capital,
        allow_intraday=allow_intraday,
        execution_policy=execution_policy,
        cfg=cfg,
        quote_store=quote_store,
    ).frame
