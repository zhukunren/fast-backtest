"""Target-weight static allocation over a shared panel-native QuoteStore."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd

from backtest.allocation.static_contracts import (
    StaticAllocationConfig,
    StaticAllocationCostConfig,
    StaticAllocationResult,
    _collect_target_codes,
    _normalize_bound,
    _target_weights_for_date,
    normalize_target_weight_schedule,
    normalize_target_weights,
    validate_explicit_trade_days,
)
from backtest.broker.engine import BrokerConfig, SimpleBroker
from backtest.constraints import check_execution_quote, volume_limited_qty
from backtest.execution_state_machine import AccountDay, AccountPhases, run_account_days
from backtest.panel_native import QuoteStore
from backtest.portfolio_quotes import mark_account_prices, positive_prices_at_rows, quote_bar_at_row, snapshot_account
from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from trading.lot_rules import buy_qty_for_budget

_EXECUTION_PRICE_COLUMNS = frozenset({"open", "close"})
_REBALANCE_SIZING_PRICE_COLUMN = "open"


@dataclass(frozen=True, slots=True)
class RebalancePlan:
    """Quantities and cash reserve frozen before either execution side runs."""

    date: pd.Timestamp
    cash_reserve: float
    sells: tuple[tuple[str, int], ...]
    buys: tuple[tuple[str, int, float], ...]


@dataclass(frozen=True, slots=True)
class RebalanceDayState:
    date: pd.Timestamp
    scheduled: bool
    plan: RebalancePlan | None
    quote_rows: Mapping[str, int]


def _validate_quote_store(
    quotes: QuoteStore, *, output_codes: tuple[str, ...], start_date: pd.Timestamp | None, end_date: pd.Timestamp | None
) -> None:
    if not isinstance(quotes, QuoteStore) or quotes.index.row_count <= 0:
        raise DataValidationError("QuoteStore must be non-empty.")
    missing_columns = sorted(
        {"trade_date", "stock_code", "open", "high", "low", "close"} - set(quotes.columns), key=str.casefold
    )
    if missing_columns:
        raise DataValidationError(f"QuoteStore missing columns: {missing_columns}")
    missing_codes = [code for code in output_codes if code not in quotes.stock_codes]
    if missing_codes:
        raise DataValidationError(f"missing quotes for target assets: {missing_codes}")

    for code in output_codes:
        stock_slice = quotes.stock_slice(code)
        dates = quotes.index.trade_dates[stock_slice]
        inside: npt.NDArray[np.bool_] = np.ones(len(dates), dtype=bool)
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
                raise DataValidationError(f"{code}: invalid {column} values, dates={sample}")


def _build_period_start_days(trade_days: pd.DatetimeIndex, period_freq: str) -> set[pd.Timestamp]:
    out: set[pd.Timestamp] = set()
    previous_period = None
    for day in trade_days:
        period = pd.Timestamp(day).to_period(period_freq)
        if period != previous_period:
            out.add(pd.Timestamp(day).normalize())
            previous_period = period
    return out


def _build_custom_rebalance_days(trade_days: pd.DatetimeIndex, raw_dates: tuple[object, ...]) -> set[pd.Timestamp]:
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
    trade_days: pd.DatetimeIndex, frequency: str, custom_dates: tuple[object, ...] = ()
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


def _trade_rejection(
    *, bar: dict[str, float | str | None] | None, code: str, side: str, config: StaticAllocationConfig
) -> str | None:
    constraints = config.trade_constraints
    if constraints is None:
        return None
    if bar is None:
        return "missing_quote"
    price_column = config.buy_price_col if side == "buy" else config.sell_price_col
    allowed, reason = check_execution_quote(
        price=bar[price_column],
        volume=bar["volume"],
        prev_close=bar["previous_close"],
        constraints=constraints,
        side=side,
        stock_code=code,
        stock_name=bar["stock_name"],
        up_limit=bar.get("up_limit"),
        down_limit=bar.get("down_limit"),
    )
    return None if allowed else reason


def _constrained_qty(
    *,
    qty: int,
    bar: dict[str, float | str | None] | None,
    code: str,
    side: str,
    position_qty: int | None,
    config: StaticAllocationConfig,
) -> int:
    return volume_limited_qty(
        qty,
        volume=bar.get("volume") if bar is not None else None,
        constraints=config.trade_constraints,
        lot_size=int(config.lot_size),
        stock_code=code,
        side=side,
        position_qty=position_qty,
    )


def _position_value(broker: SimpleBroker, code: str, price: float | None) -> float:
    position = broker.positions.get(code)
    if position is None or int(position.qty) <= 0:
        return 0.0
    value_price = position.last_price if price is None else price
    try:
        value_price = float(value_price)
    except (TypeError, ValueError):
        return 0.0
    if not np.isfinite(value_price) or value_price <= 0:
        return 0.0
    return float(position.qty) * value_price


def _normalize_execution_price_column(value: object, *, field_name: str) -> str:
    column = str(value or "").strip().lower()
    if column not in _EXECUTION_PRICE_COLUMNS:
        raise DataValidationError(
            f"{field_name} must be open or close; high/low cannot define a causal execution phase."
        )
    return column


def _planned_rebalance_delta(
    *, code: str, current_qty: int, target_value: float, sizing_price: float | None, lot_size: int
) -> tuple[str, int, float] | None:
    if sizing_price is None or sizing_price <= 0:
        return None
    try:
        current_value = float(current_qty) * float(sizing_price)
    except (OverflowError, ValueError):
        return None
    excess_value = current_value - float(target_value)
    if excess_value > sizing_price:
        try:
            qty = int(excess_value // sizing_price)
        except (OverflowError, ValueError):
            return None
        return ("sell", qty, excess_value) if qty > 0 else None

    gap_value = float(target_value) - current_value
    if gap_value > sizing_price:
        try:
            qty = buy_qty_for_budget(code, budget=gap_value, sizing_price=sizing_price, lot_size=lot_size)
        except (OverflowError, ValueError):
            return None
        return ("buy", qty, gap_value) if qty > 0 else None
    return None


def _plan_rebalance(
    broker: SimpleBroker,
    *,
    date: pd.Timestamp,
    quotes: QuoteStore,
    quote_rows: Mapping[str, int],
    target_weights: Mapping[str, float],
    config: StaticAllocationConfig,
) -> RebalancePlan | None:
    # Closing execution prices cannot feed back into opening target quantities.
    sizing_prices = positive_prices_at_rows(quotes, quote_rows.items(), column=_REBALANCE_SIZING_PRICE_COLUMN)
    equity_before = mark_account_prices(broker, sizing_prices, date, log_missing=True).equity
    if equity_before <= 0:
        return None
    target_exposure = 1.0 - float(config.cash_buffer_pct)
    targets = {code: float(equity_before) * target_exposure * weight for code, weight in target_weights.items()}
    cash_reserve = max(float(equity_before) * float(config.cash_buffer_pct), 0.0)

    sell_plans: list[tuple[str, int]] = []
    buy_plans: list[tuple[str, int, float]] = []
    plan_codes = sorted(set(broker.positions) | set(target_weights), key=str.casefold)
    for code in plan_codes:
        current_qty = broker.position_qty(code)
        if code not in target_weights:
            if current_qty > 0:
                sell_plans.append((code, current_qty))
            continue
        planned_delta = _planned_rebalance_delta(
            code=code,
            current_qty=current_qty,
            target_value=targets[code],
            sizing_price=sizing_prices.get(code),
            lot_size=int(config.lot_size),
        )
        if planned_delta is None:
            continue
        side, qty, value_delta = planned_delta
        if side == "sell":
            sell_plans.append((code, qty))
        else:
            buy_plans.append((code, qty, value_delta))

    return RebalancePlan(date=date, cash_reserve=cash_reserve, sells=tuple(sell_plans), buys=tuple(buy_plans))


def _execute_rebalance_sells(
    broker: SimpleBroker,
    plan: RebalancePlan,
    *,
    quotes: QuoteStore,
    quote_rows: Mapping[str, int],
    config: StaticAllocationConfig,
    price_column: str,
) -> None:
    date = plan.date
    for code, planned_qty in plan.sells:
        bar = quote_bar_at_row(quotes, code=code, row=quote_rows.get(code, -1), constraints=config.trade_constraints)
        price = bar[price_column] if bar is not None else None
        if price is None or price <= 0:
            continue
        if _trade_rejection(bar=bar, code=code, side="sell", config=config) is not None:
            continue
        qty = _constrained_qty(
            qty=planned_qty, bar=bar, code=code, side="sell", position_qty=broker.position_qty(code), config=config
        )
        if qty > 0:
            broker.sell(trade_date=str(date.date()), stock_code=code, price=price, qty=qty, note="rebalance")


def _execute_rebalance_buys(
    broker: SimpleBroker,
    plan: RebalancePlan,
    *,
    quotes: QuoteStore,
    quote_rows: Mapping[str, int],
    config: StaticAllocationConfig,
    price_column: str,
) -> None:
    date = plan.date
    for code, planned_qty, _gap_value in sorted(plan.buys, key=lambda item: (-item[2], item[0].casefold())):
        bar = quote_bar_at_row(quotes, code=code, row=quote_rows.get(code, -1), constraints=config.trade_constraints)
        price = bar[price_column] if bar is not None else None
        if price is None or price <= 0:
            continue
        if _trade_rejection(bar=bar, code=code, side="buy", config=config) is not None:
            continue
        available_cash = max(float(broker.cash) - plan.cash_reserve, 0.0)
        if available_cash <= 0:
            break
        cash_limited_qty = buy_qty_for_budget(
            code, budget=available_cash, sizing_price=price, lot_size=int(config.lot_size)
        )
        qty = min(planned_qty, cash_limited_qty)
        qty = _constrained_qty(qty=qty, bar=bar, code=code, side="buy", position_qty=None, config=config)
        if qty > 0:
            broker.buy(trade_date=str(date.date()), stock_code=code, price=price, qty=qty, cash_budget=available_cash)


def _build_daily_row(
    broker: SimpleBroker,
    *,
    date: pd.Timestamp,
    quotes: QuoteStore,
    quote_rows: Mapping[str, int],
    output_codes: tuple[str, ...],
    mark_price_col: str,
    initial_capital: float,
    rebalance: bool,
) -> dict[str, object]:
    close_map = positive_prices_at_rows(quotes, quote_rows.items(), column=mark_price_col)
    mark = mark_account_prices(broker, close_map, date, log_missing=True)
    equity = mark.equity
    snapshot = snapshot_account(broker, mark, date, initial_capital=initial_capital, clamp_position_value=True)
    snapshot_row = snapshot.to_record()
    row: dict[str, object] = {
        COL_TRADE_DATE: snapshot_row.pop("trade_date"),
        **snapshot_row,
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
        for code, position in sorted(broker.positions.items(), key=lambda item: item[0].casefold())
        if int(position.qty) > 0
    ]
    return pd.DataFrame(rows, columns=["stock_code", "qty", "avg_cost", "last_price", "last_date"])


def _orders_frame(broker: SimpleBroker) -> pd.DataFrame:
    return pd.DataFrame([order.to_intent().to_record() for order in broker.orders]) if broker.orders else pd.DataFrame()


def _fills_frame(broker: SimpleBroker) -> pd.DataFrame:
    return pd.DataFrame([fill.to_event().to_record() for fill in broker.fills]) if broker.fills else pd.DataFrame()


def run_static_allocation_backtest(
    quotes: QuoteStore, config: StaticAllocationConfig, *, check_cancelled: Callable[[], None] | None = None
) -> StaticAllocationResult:
    if check_cancelled is not None:
        check_cancelled()
    if config.initial_capital <= 0:
        raise DataValidationError("initial_capital must be positive.")
    if config.lot_size < 1:
        raise DataValidationError("lot_size must be at least 1.")
    if not (0.0 <= float(config.cash_buffer_pct) < 1.0):
        raise DataValidationError("cash_buffer_pct must be in [0, 1).")
    buy_price_col = _normalize_execution_price_column(config.buy_price_col, field_name="buy_price_col")
    sell_price_col = _normalize_execution_price_column(config.sell_price_col, field_name="sell_price_col")

    target_weights = normalize_target_weights(config.target_weights, normalize=bool(config.normalize_weights))
    target_weight_schedule = normalize_target_weight_schedule(
        config.target_weight_schedule, normalize=bool(config.normalize_weights)
    )
    output_codes = _collect_target_codes(target_weights, target_weight_schedule)
    start_date = _normalize_bound(config.start_date)
    end_date = _normalize_bound(config.end_date)
    _validate_quote_store(quotes, output_codes=output_codes, start_date=start_date, end_date=end_date)
    trade_days = validate_explicit_trade_days(
        config.trade_days, start_date=start_date, end_date=end_date, name="StaticAllocationConfig.trade_days"
    )
    rebalance_days = _build_rebalance_days(trade_days, config.rebalance_frequency, tuple(config.rebalance_dates or ()))
    broker = SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=float(config.initial_capital),
            lot_size=int(config.lot_size),
            allow_partial_fill=config.allow_partial_fill,
            cash_buffer_pct=float(config.cash_buffer_pct),
        ),
        cost_cfg=config.cost,
        action_schedule=config.corporate_actions,
    )

    rows: list[dict[str, object]] = []

    active: RebalanceDayState | None = None

    def _prepare_open(day: AccountDay) -> None:
        nonlocal active
        date = day.date
        quote_rows = dict(quotes.positions_on_date(output_codes, date))
        rebalance = date in rebalance_days
        plan = (
            _plan_rebalance(
                broker,
                date=date,
                quotes=quotes,
                quote_rows=quote_rows,
                target_weights=_target_weights_for_date(target_weights, target_weight_schedule, date),
                config=config,
            )
            if rebalance
            else None
        )
        active = RebalanceDayState(date, rebalance, plan, quote_rows)

    def _current(day: AccountDay) -> RebalanceDayState:
        if active is None or active.date != day.date:
            raise DataValidationError("rebalance phase has no matching opening plan")
        return active

    def _execute_sells(day: AccountDay) -> None:
        state = _current(day)
        if state.plan is not None:
            _execute_rebalance_sells(
                broker,
                state.plan,
                quotes=quotes,
                quote_rows=state.quote_rows,
                config=config,
                price_column=sell_price_col,
            )

    def _execute_buys(day: AccountDay) -> None:
        state = _current(day)
        if state.plan is not None:
            _execute_rebalance_buys(
                broker,
                state.plan,
                quotes=quotes,
                quote_rows=state.quote_rows,
                config=config,
                price_column=buy_price_col,
            )

    def _snapshot_phase(day: AccountDay) -> None:
        state = _current(day)
        broker.end_trade_day(day.date.date().isoformat())
        rows.append(
            _build_daily_row(
                broker,
                date=day.date,
                quotes=quotes,
                quote_rows=state.quote_rows,
                output_codes=output_codes,
                mark_price_col=config.mark_price_col,
                initial_capital=float(config.initial_capital),
                rebalance=state.scheduled,
            )
        )

    run_account_days(
        broker=broker,
        trade_days=trade_days,
        phases=AccountPhases(
            open_prepare=_prepare_open,
            open_exits=_execute_sells if sell_price_col == "open" else None,
            open_entries=_execute_buys if buy_price_col == "open" else None,
            close_exits=_execute_sells if sell_price_col == "close" else None,
            close_entries=_execute_buys if buy_price_col == "close" else None,
            snapshot=_snapshot_phase,
        ),
        check_cancelled=check_cancelled,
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
        corporate_actions=tuple(broker.action_account.journal) if broker.action_account else (),
    )


__all__ = [
    "StaticAllocationConfig",
    "StaticAllocationCostConfig",
    "StaticAllocationResult",
    "normalize_target_weights",
    "normalize_target_weight_schedule",
    "run_static_allocation_backtest",
]
