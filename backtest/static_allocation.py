"""Target-weight static allocation backtest with periodic rebalancing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np
import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.exceptions import DataValidationError
from core.invariants import ensure_trade_date_normalized
from trading.lot_rules import normalize_buy_qty

from .broker.engine import BrokerConfig, SimpleBroker


_REQUIRED_PRICE_COLUMNS = (COL_TRADE_DATE, COL_STOCK_CODE, "open", "high", "low", "close")
_WEIGHT_SUM_TOL = 1e-8


@dataclass(frozen=True, slots=True)
class StaticAllocationCostConfig:
    enable: bool = True
    commission_rate: float = 0.0003
    min_commission: float = 0.0
    stamp_duty_rate: float = 0.0
    slippage_bps: float = 0.0
    include_buy_commission: bool = True
    include_sell_commission: bool = True


@dataclass(frozen=True, slots=True)
class StaticAllocationConfig:
    target_weights: Mapping[str, float]
    target_weight_schedule: Mapping[object, Mapping[str, float]] | None = None
    initial_capital: float = 1_000_000.0
    lot_size: int = 100
    cash_buffer_pct: float = 0.0
    rebalance_frequency: str = "month_start"
    rebalance_dates: tuple[object, ...] = ()
    buy_price_col: str = "open"
    sell_price_col: str = "open"
    mark_price_col: str = "close"
    start_date: str | pd.Timestamp | None = None
    end_date: str | pd.Timestamp | None = None
    cost: StaticAllocationCostConfig = StaticAllocationCostConfig()
    normalize_weights: bool = False


@dataclass(frozen=True, slots=True)
class StaticAllocationResult:
    merged_df: pd.DataFrame
    orders_df: pd.DataFrame
    fills_df: pd.DataFrame
    positions_df: pd.DataFrame
    target_weights: dict[str, float]


def normalize_target_weights(
    target_weights: Mapping[str, float],
    *,
    normalize: bool = False,
) -> dict[str, float]:
    if not isinstance(target_weights, Mapping) or not target_weights:
        raise DataValidationError("target_weights must be a non-empty mapping.")

    out: dict[str, float] = {}
    for raw_code, raw_weight in target_weights.items():
        code = str(raw_code or "").strip().upper()
        if not code:
            raise DataValidationError("target_weights contains an empty stock_code.")
        if code in out:
            raise DataValidationError(f"target_weights contains duplicate stock_code after normalization: {code}")
        try:
            weight = float(raw_weight)
        except Exception as exc:
            raise DataValidationError(f"target weight for {code} is not numeric: {raw_weight!r}") from exc
        if not np.isfinite(weight) or weight < 0:
            raise DataValidationError(f"target weight for {code} must be finite and non-negative.")
        if weight <= 0:
            continue
        out[code] = weight

    if not out:
        raise DataValidationError("target_weights must contain at least one positive weight.")
    total = float(sum(out.values()))
    if total <= 0:
        raise DataValidationError("target_weights sum must be positive.")
    if normalize:
        return {code: weight / total for code, weight in sorted(out.items(), key=lambda item: item[0].casefold())}
    if abs(total - 1.0) > _WEIGHT_SUM_TOL:
        raise DataValidationError(f"target_weights must sum to 1.0, got {total:.12f}.")
    return {code: weight for code, weight in sorted(out.items(), key=lambda item: item[0].casefold())}


def normalize_target_weight_schedule(
    target_weight_schedule: Mapping[object, Mapping[str, float]] | None,
    *,
    normalize: bool = False,
) -> tuple[tuple[pd.Timestamp, dict[str, float]], ...]:
    if not target_weight_schedule:
        return ()
    if not isinstance(target_weight_schedule, Mapping):
        raise DataValidationError("target_weight_schedule must be a mapping of date -> target_weights.")

    out: list[tuple[pd.Timestamp, dict[str, float]]] = []
    seen_dates: set[pd.Timestamp] = set()
    for raw_date, raw_weights in target_weight_schedule.items():
        date = _normalize_bound(raw_date)
        if date is None:
            raise DataValidationError("target_weight_schedule contains an empty effective date.")
        if date in seen_dates:
            raise DataValidationError(f"target_weight_schedule contains duplicate effective date: {date.date()}")
        seen_dates.add(date)
        out.append(
            (
                date,
                normalize_target_weights(raw_weights, normalize=normalize),
            )
        )
    return tuple(sorted(out, key=lambda item: item[0]))


def _target_weights_for_date(
    base_weights: Mapping[str, float],
    schedule: tuple[tuple[pd.Timestamp, dict[str, float]], ...],
    date: pd.Timestamp,
) -> Mapping[str, float]:
    active: Mapping[str, float] = base_weights
    current = pd.Timestamp(date).normalize()
    for effective_date, weights in schedule:
        if current < effective_date:
            break
        active = weights
    return active


def _collect_target_codes(
    base_weights: Mapping[str, float],
    schedule: tuple[tuple[pd.Timestamp, dict[str, float]], ...],
) -> tuple[str, ...]:
    codes = set(base_weights)
    for _effective_date, weights in schedule:
        codes.update(weights)
    return tuple(sorted(codes, key=str.casefold))


def _normalize_bound(value: str | pd.Timestamp | None) -> pd.Timestamp | None:
    if value is None or str(value).strip() == "":
        return None
    return pd.Timestamp(value).normalize()


def _normalize_price_frame(
    stock_code: str,
    frame: pd.DataFrame,
    *,
    start_date: pd.Timestamp | None,
    end_date: pd.Timestamp | None,
) -> pd.DataFrame:
    if frame is None or frame.empty:
        raise DataValidationError(f"{stock_code}: price frame is empty.")
    missing = [col for col in _REQUIRED_PRICE_COLUMNS if col not in frame.columns]
    if missing:
        raise DataValidationError(f"{stock_code}: price frame missing columns: {missing}")

    out = ensure_trade_date_normalized(frame.copy(), col=COL_TRADE_DATE)
    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    if start_date is not None:
        out = out.loc[out[COL_TRADE_DATE].ge(start_date)].copy()
    if end_date is not None:
        out = out.loc[out[COL_TRADE_DATE].le(end_date)].copy()
    if out.empty:
        raise DataValidationError(f"{stock_code}: no price rows inside requested window.")

    for col in ("open", "high", "low", "close", "volume"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    for col in ("open", "high", "low", "close"):
        bad_mask = out[col].isna() | ~np.isfinite(out[col].to_numpy(dtype="float64", copy=False)) | (out[col] <= 0)
        if bool(bad_mask.any()):
            sample = out.loc[bad_mask, [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
            raise DataValidationError(f"{stock_code}: invalid {col} values, sample={sample}")

    out = out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    if out[COL_TRADE_DATE].duplicated().any():
        sample = out.loc[out[COL_TRADE_DATE].duplicated(), [COL_TRADE_DATE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: duplicate trade_date rows, sample={sample}")
    return out


def _prepare_price_frames(
    price_frames: Mapping[str, pd.DataFrame],
    *,
    target_weights: Mapping[str, float],
    start_date: pd.Timestamp | None,
    end_date: pd.Timestamp | None,
) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    source_by_folded = {str(code).strip().upper(): frame for code, frame in price_frames.items()}
    for code in target_weights:
        frame = source_by_folded.get(code)
        if frame is None:
            raise DataValidationError(f"missing price frame for target asset: {code}")
        frames[code] = _normalize_price_frame(code, frame, start_date=start_date, end_date=end_date)
    return frames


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
