"""Target-weight static allocation backtest with periodic rebalancing."""

from __future__ import annotations

from typing import Mapping

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from trading.lot_rules import normalize_buy_qty

from .broker.engine import BrokerConfig, SimpleBroker
from .static_allocation_contracts import (
    StaticAllocationConfig,
    StaticAllocationCostConfig,
    StaticAllocationResult,
    _collect_target_codes,
    _normalize_bound,
    _prepare_price_frames,
    _target_weights_for_date,
    normalize_target_weight_schedule,
    normalize_target_weights,
)


def _build_trade_days(frames: Mapping[str, pd.DataFrame]) -> pd.DatetimeIndex:
    days: list[pd.Timestamp] = []
    for frame in frames.values():
        days.extend(pd.to_datetime(frame[COL_TRADE_DATE], errors="raise").dt.normalize().tolist())
    if not days:
        raise DataValidationError("price frames contain no trade days.")
    return pd.DatetimeIndex(sorted(set(days)))


def _build_period_start_days(trade_days: pd.DatetimeIndex, period_freq: str) -> set[pd.Timestamp]:
    if len(trade_days) == 0:
        return set()
    out: set[pd.Timestamp] = set()
    previous_period = None
    for day in trade_days:
        period = pd.Timestamp(day).to_period(period_freq)
        if period != previous_period:
            out.add(pd.Timestamp(day).normalize())
            previous_period = period
    return out


def _build_custom_rebalance_days(
    trade_days: pd.DatetimeIndex,
    raw_dates: tuple[object, ...],
) -> set[pd.Timestamp]:
    if len(trade_days) == 0 or not raw_dates:
        return set()
    days = pd.DatetimeIndex(trade_days).sort_values()
    out: set[pd.Timestamp] = set()
    for raw_date in raw_dates:
        target = _normalize_bound(raw_date)
        if target is None:
            continue
        idx = int(days.searchsorted(target, side="left"))
        if idx < len(days):
            out.add(pd.Timestamp(days[idx]).normalize())
    return out


def _build_rebalance_days(
    trade_days: pd.DatetimeIndex,
    frequency: str,
    custom_dates: tuple[object, ...] = (),
) -> set[pd.Timestamp]:
    if custom_dates:
        return _build_custom_rebalance_days(trade_days, custom_dates)
    value = str(frequency or "month_start").strip().lower()
    if value in {"month_start", "monthly", "month"}:
        return _build_period_start_days(trade_days, "M")
    if value in {"quarter_start", "quarterly", "quarter", "q"}:
        return _build_period_start_days(trade_days, "Q-DEC")
    if value in {"year_start", "yearly", "annual", "year", "y"}:
        return _build_period_start_days(trade_days, "Y-DEC")
    if value in {"daily", "day", "every_day"}:
        return {pd.Timestamp(day).normalize() for day in trade_days}
    if value in {"custom", "fixed_dates", "dates"}:
        return set()
    raise DataValidationError(f"unsupported rebalance_frequency: {frequency!r}")


def _indexed_frames(frames: Mapping[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    indexed: dict[str, pd.DataFrame] = {}
    for code, frame in frames.items():
        temp = frame.set_index(COL_TRADE_DATE, drop=False)
        temp.index = pd.DatetimeIndex(temp.index).normalize()
        indexed[code] = temp
    return indexed


def _price_map_for_date(
    frames: Mapping[str, pd.DataFrame],
    *,
    date: pd.Timestamp,
    column: str,
) -> dict[str, float]:
    out: dict[str, float] = {}
    date = pd.Timestamp(date).normalize()
    for code, frame in frames.items():
        if column not in frame.columns or date not in frame.index:
            continue
        value = frame.at[date, column]
        try:
            price = float(value)
        except Exception:
            continue
        if np.isfinite(price) and price > 0:
            out[code] = price
    return out


def _position_value(broker: SimpleBroker, code: str, price: float | None) -> float:
    if price is None:
        return 0.0
    pos = broker.positions.get(code)
    if pos is None or int(pos.qty) <= 0:
        return 0.0
    return float(pos.qty) * float(price)


def _run_rebalance(
    broker: SimpleBroker,
    *,
    date: pd.Timestamp,
    price_frames: Mapping[str, pd.DataFrame],
    target_weights: Mapping[str, float],
    config: StaticAllocationConfig,
) -> None:
    sell_prices = _price_map_for_date(price_frames, date=date, column=config.sell_price_col)
    buy_prices = _price_map_for_date(price_frames, date=date, column=config.buy_price_col)
    rebalance_prices = dict(sell_prices)
    rebalance_prices.update(buy_prices)
    equity_before = broker.mark_to_market(rebalance_prices, trade_date=str(date.date()), log_missing=True)
    if equity_before <= 0:
        return
    targets = {code: float(equity_before) * weight for code, weight in target_weights.items()}

    sell_codes = sorted(set(broker.positions) | set(target_weights), key=str.casefold)
    for code in sell_codes:
        price = sell_prices.get(code)
        if price is None or price <= 0:
            continue
        current_value = _position_value(broker, code, price)
        target_value = float(targets.get(code, 0.0))
        excess_value = current_value - target_value
        if excess_value <= price:
            continue
        qty_to_sell = int(excess_value // price)
        if qty_to_sell <= 0:
            continue
        broker.sell(
            trade_date=str(date.date()),
            stock_code=code,
            price=price,
            qty=qty_to_sell,
            note="rebalance",
        )

    gaps: list[tuple[str, float]] = []
    for code in sorted(target_weights, key=str.casefold):
        price = buy_prices.get(code)
        if price is None or price <= 0:
            continue
        current_value = _position_value(broker, code, price)
        gap_value = targets[code] - current_value
        if gap_value > price:
            gaps.append((code, gap_value))

    gaps.sort(key=lambda item: (-item[1], item[0].casefold()))
    for code, gap_value in gaps:
        price = buy_prices.get(code)
        if price is None or price <= 0:
            continue
        available_cash = float(broker.cash) * (1.0 - float(config.cash_buffer_pct))
        if available_cash <= 0:
            break
        budget = min(float(gap_value), available_cash)
        qty = normalize_buy_qty(code, int(budget // price), lot_size=int(config.lot_size))
        if qty <= 0:
            continue
        broker.buy(
            trade_date=str(date.date()),
            stock_code=code,
            price=price,
            qty=qty,
        )


def _build_daily_row(
    broker: SimpleBroker,
    *,
    date: pd.Timestamp,
    price_frames: Mapping[str, pd.DataFrame],
    output_codes: tuple[str, ...],
    mark_price_col: str,
    initial_capital: float,
    rebalance: bool,
) -> dict[str, object]:
    close_map = _price_map_for_date(price_frames, date=date, column=mark_price_col)
    equity = broker.mark_to_market(close_map, trade_date=str(date.date()), log_missing=True)
    position_value = max(float(equity) - float(broker.cash), 0.0)
    row: dict[str, object] = {
        COL_TRADE_DATE: pd.Timestamp(date).normalize(),
        "equity": float(equity),
        "cash": float(broker.cash),
        "position_value": float(position_value),
        "utilization_rate": float(position_value / equity) if equity else 0.0,
        "net_value": float(equity / initial_capital) if initial_capital else np.nan,
        "sum_net_value": float(equity / initial_capital) if initial_capital else np.nan,
        "rebalance": bool(rebalance),
    }
    for code in output_codes:
        value = _position_value(broker, code, close_map.get(code))
        row[f"weight_{code}"] = float(value / equity) if equity else 0.0
        row[f"qty_{code}"] = int(broker.position_qty(code))
    return row


def _positions_frame(broker: SimpleBroker) -> pd.DataFrame:
    rows = [
        {
            "stock_code": code,
            "qty": int(pos.qty),
            "avg_cost": float(pos.avg_cost),
            "last_price": float(pos.last_price),
            "last_date": pos.last_date,
        }
        for code, pos in sorted(broker.positions.items(), key=lambda item: item[0].casefold())
        if int(pos.qty) > 0
    ]
    return pd.DataFrame(rows, columns=["stock_code", "qty", "avg_cost", "last_price", "last_date"])


def _orders_frame(broker: SimpleBroker) -> pd.DataFrame:
    return pd.DataFrame([order.__dict__ for order in broker.orders]) if broker.orders else pd.DataFrame()


def _fills_frame(broker: SimpleBroker) -> pd.DataFrame:
    return pd.DataFrame([fill.__dict__ for fill in broker.fills]) if broker.fills else pd.DataFrame()


def run_static_allocation_backtest(
    price_frames: Mapping[str, pd.DataFrame],
    config: StaticAllocationConfig,
) -> StaticAllocationResult:
    if not price_frames:
        raise DataValidationError("price_frames must be non-empty.")
    if config.initial_capital <= 0:
        raise DataValidationError("initial_capital must be positive.")
    if config.lot_size < 1:
        raise DataValidationError("lot_size must be at least 1.")
    if not (0.0 <= float(config.cash_buffer_pct) < 1.0):
        raise DataValidationError("cash_buffer_pct must be in [0, 1).")

    target_weights = normalize_target_weights(
        config.target_weights,
        normalize=bool(config.normalize_weights),
    )
    target_weight_schedule = normalize_target_weight_schedule(
        config.target_weight_schedule,
        normalize=bool(config.normalize_weights),
    )
    output_codes = _collect_target_codes(target_weights, target_weight_schedule)
    start_date = _normalize_bound(config.start_date)
    end_date = _normalize_bound(config.end_date)
    frames = _prepare_price_frames(
        price_frames,
        target_weights={code: 1.0 for code in output_codes},
        start_date=start_date,
        end_date=end_date,
    )
    indexed = _indexed_frames(frames)
    trade_days = _build_trade_days(frames)
    rebalance_days = _build_rebalance_days(
        trade_days,
        config.rebalance_frequency,
        tuple(config.rebalance_dates or ()),
    )

    broker = SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=float(config.initial_capital),
            lot_size=int(config.lot_size),
            allow_partial_fill=True,
            cash_buffer_pct=float(config.cash_buffer_pct),
        ),
        cost_cfg=config.cost,
    )

    rows: list[dict[str, object]] = []
    for day in trade_days:
        date = pd.Timestamp(day).normalize()
        active_target_weights = _target_weights_for_date(target_weights, target_weight_schedule, date)
        rebalance = date in rebalance_days
        if rebalance:
            _run_rebalance(
                broker,
                date=date,
                price_frames=indexed,
                target_weights=active_target_weights,
                config=config,
            )
        rows.append(
            _build_daily_row(
                broker,
                date=date,
                price_frames=indexed,
                output_codes=output_codes,
                mark_price_col=config.mark_price_col,
                initial_capital=float(config.initial_capital),
                rebalance=rebalance,
            )
        )

    merged_df = pd.DataFrame(rows)
    if not merged_df.empty:
        merged_df = merged_df.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
        daily_return = pd.to_numeric(merged_df["net_value"], errors="coerce").pct_change()
        if len(daily_return) > 0:
            daily_return.iloc[0] = float(merged_df["net_value"].iloc[0]) - 1.0
        merged_df["daily_return"] = daily_return.replace([np.inf, -np.inf], np.nan).fillna(0.0)

    return StaticAllocationResult(
        merged_df=merged_df,
        orders_df=_orders_frame(broker),
        fills_df=_fills_frame(broker),
        positions_df=_positions_frame(broker),
        target_weights=dict(target_weights),
    )


__all__ = [
    "StaticAllocationConfig",
    "StaticAllocationCostConfig",
    "StaticAllocationResult",
    "normalize_target_weights",
    "normalize_target_weight_schedule",
    "run_static_allocation_backtest",
]
