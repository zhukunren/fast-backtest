"""Target-weight static allocation over a shared panel-native QuoteStore."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from trading.lot_rules import normalize_buy_qty

from .broker.engine import BrokerConfig, SimpleBroker
from .panel_native import QuoteStore
from .static_allocation_contracts import (
    StaticAllocationConfig,
    StaticAllocationCostConfig,
    StaticAllocationResult,
    _collect_target_codes,
    _normalize_bound,
    _target_weights_for_date,
    normalize_target_weight_schedule,
    normalize_target_weights,
)


def _validate_quote_store(
    quotes: QuoteStore,
    *,
    output_codes: tuple[str, ...],
    start_date: pd.Timestamp | None,
    end_date: pd.Timestamp | None,
) -> None:
    if not isinstance(quotes, QuoteStore) or quotes.index.row_count <= 0:
        raise DataValidationError("QuoteStore must be non-empty.")
    missing_columns = sorted(
        {"trade_date", "stock_code", "open", "high", "low", "close"}
        - set(quotes.columns),
        key=str.casefold,
    )
    if missing_columns:
        raise DataValidationError(f"QuoteStore missing columns: {missing_columns}")
    missing_codes = [code for code in output_codes if code not in quotes.stock_codes]
    if missing_codes:
        raise DataValidationError(f"missing quotes for target assets: {missing_codes}")

    for code in output_codes:
        stock_slice = quotes.stock_slice(code)
        dates = quotes.index.trade_dates[stock_slice]
        inside = np.ones(len(dates), dtype=bool)
        if start_date is not None:
            inside &= dates >= np.datetime64(start_date, "ns")
        if end_date is not None:
            inside &= dates <= np.datetime64(end_date, "ns")
        if not bool(inside.any()):
            raise DataValidationError(f"{code}: no price rows inside requested window.")
        for column in ("open", "high", "low", "close"):
            try:
                values = np.asarray(quotes.column(column)[stock_slice][inside], dtype=np.float64)
            except (TypeError, ValueError) as exc:
                raise DataValidationError(f"{code}: invalid {column} dtype") from exc
            invalid = ~np.isfinite(values) | (values <= 0)
            if bool(invalid.any()):
                bad_dates = dates[inside][invalid][:5]
                sample = [pd.Timestamp(value).strftime("%Y-%m-%d") for value in bad_dates]
                raise DataValidationError(
                    f"{code}: invalid {column} values, dates={sample}"
                )


def _build_trade_days(
    quotes: QuoteStore,
    *,
    output_codes: tuple[str, ...],
    start_date: pd.Timestamp | None,
    end_date: pd.Timestamp | None,
) -> pd.DatetimeIndex:
    date_arrays: list[np.ndarray] = []
    for code in output_codes:
        dates = quotes.index.trade_dates[quotes.stock_slice(code)]
        if start_date is not None:
            dates = dates[dates >= np.datetime64(start_date, "ns")]
        if end_date is not None:
            dates = dates[dates <= np.datetime64(end_date, "ns")]
        if len(dates):
            date_arrays.append(dates)
    if not date_arrays:
        raise DataValidationError("QuoteStore contains no trade days in the requested window.")
    return pd.DatetimeIndex(np.unique(np.concatenate(date_arrays)))


def _build_period_start_days(
    trade_days: pd.DatetimeIndex,
    period_freq: str,
) -> set[pd.Timestamp]:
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


def _price_map_for_date(
    quotes: QuoteStore,
    *,
    codes: tuple[str, ...],
    date: pd.Timestamp,
    column: str,
) -> dict[str, float]:
    if column not in quotes.columns:
        return {}
    values = quotes.column(column)
    out: dict[str, float] = {}
    for code in codes:
        row = quotes.position(code, date)
        if row < 0:
            continue
        try:
            price = float(values[row])
        except (TypeError, ValueError):
            continue
        if np.isfinite(price) and price > 0:
            out[code] = price
    return out


def _position_value(broker: SimpleBroker, code: str, price: float | None) -> float:
    if price is None:
        return 0.0
    position = broker.positions.get(code)
    if position is None or int(position.qty) <= 0:
        return 0.0
    return float(position.qty) * float(price)


def _run_rebalance(
    broker: SimpleBroker,
    *,
    date: pd.Timestamp,
    quotes: QuoteStore,
    output_codes: tuple[str, ...],
    target_weights: Mapping[str, float],
    config: StaticAllocationConfig,
) -> None:
    sell_prices = _price_map_for_date(
        quotes,
        codes=output_codes,
        date=date,
        column=config.sell_price_col,
    )
    buy_prices = _price_map_for_date(
        quotes,
        codes=output_codes,
        date=date,
        column=config.buy_price_col,
    )
    rebalance_prices = dict(sell_prices)
    rebalance_prices.update(buy_prices)
    equity_before = broker.mark_to_market(
        rebalance_prices,
        trade_date=str(date.date()),
        log_missing=True,
    )
    if equity_before <= 0:
        return
    targets = {
        code: float(equity_before) * weight
        for code, weight in target_weights.items()
    }

    sell_codes = sorted(set(broker.positions) | set(target_weights), key=str.casefold)
    for code in sell_codes:
        price = sell_prices.get(code)
        if price is None or price <= 0:
            continue
        current_value = _position_value(broker, code, price)
        excess_value = current_value - float(targets.get(code, 0.0))
        if excess_value <= price:
            continue
        qty_to_sell = int(excess_value // price)
        if qty_to_sell > 0:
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
        gap_value = targets[code] - _position_value(broker, code, price)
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
        if qty > 0:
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
    quotes: QuoteStore,
    output_codes: tuple[str, ...],
    mark_price_col: str,
    initial_capital: float,
    rebalance: bool,
) -> dict[str, object]:
    close_map = _price_map_for_date(
        quotes,
        codes=output_codes,
        date=date,
        column=mark_price_col,
    )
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
            "qty": int(position.qty),
            "avg_cost": float(position.avg_cost),
            "last_price": float(position.last_price),
            "last_date": position.last_date,
        }
        for code, position in sorted(
            broker.positions.items(), key=lambda item: item[0].casefold()
        )
        if int(position.qty) > 0
    ]
    return pd.DataFrame(
        rows,
        columns=["stock_code", "qty", "avg_cost", "last_price", "last_date"],
    )


def _orders_frame(broker: SimpleBroker) -> pd.DataFrame:
    return (
        pd.DataFrame([order.__dict__ for order in broker.orders])
        if broker.orders
        else pd.DataFrame()
    )


def _fills_frame(broker: SimpleBroker) -> pd.DataFrame:
    return (
        pd.DataFrame([fill.__dict__ for fill in broker.fills])
        if broker.fills
        else pd.DataFrame()
    )


def run_static_allocation_backtest(
    quotes: QuoteStore,
    config: StaticAllocationConfig,
) -> StaticAllocationResult:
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
    _validate_quote_store(
        quotes,
        output_codes=output_codes,
        start_date=start_date,
        end_date=end_date,
    )
    trade_days = _build_trade_days(
        quotes,
        output_codes=output_codes,
        start_date=start_date,
        end_date=end_date,
    )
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
        active_weights = _target_weights_for_date(
            target_weights,
            target_weight_schedule,
            date,
        )
        rebalance = date in rebalance_days
        if rebalance:
            _run_rebalance(
                broker,
                date=date,
                quotes=quotes,
                output_codes=output_codes,
                target_weights=active_weights,
                config=config,
            )
        rows.append(
            _build_daily_row(
                broker,
                date=date,
                quotes=quotes,
                output_codes=output_codes,
                mark_price_col=config.mark_price_col,
                initial_capital=float(config.initial_capital),
                rebalance=rebalance,
            )
        )

    merged_df = pd.DataFrame(rows)
    if not merged_df.empty:
        merged_df = merged_df.sort_values(
            COL_TRADE_DATE,
            kind="mergesort",
        ).reset_index(drop=True)
        daily_return = pd.to_numeric(merged_df["net_value"], errors="coerce").pct_change()
        if len(daily_return) > 0:
            daily_return.iloc[0] = float(merged_df["net_value"].iloc[0]) - 1.0
        merged_df["daily_return"] = daily_return.replace(
            [np.inf, -np.inf],
            np.nan,
        ).fillna(0.0)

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
