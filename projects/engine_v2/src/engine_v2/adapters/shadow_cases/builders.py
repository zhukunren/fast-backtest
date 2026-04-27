"""Shared shadow case construction helpers for Engine V2 shadow runs."""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2 import RunSpec
from engine_v2.adapters.shadow_contracts import (
    ShadowCase,
    ShadowEvidenceExpectation,
    ShadowExpectation,
    _coerce_int,
    _coerce_trade_date,
    _normalize_shadow_frame,
)
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionSide, ExecutionTiming, Frequency, Order, OrderType, TimeInForce
from engine_v2.portfolio import (
    PortfolioContext,
    SignalPassthroughPortfolioPolicy,
    TopNEqualWeightPortfolioPolicy,
)
from engine_v2.strategy import LegacySignalAdapter

def _build_shadow_price_frames(case: ShadowCase) -> dict[str, pd.DataFrame]:
    normalized = _normalize_shadow_frame(case.frame)
    frames: dict[str, pd.DataFrame] = {}
    for symbol, group in normalized.groupby("stock_code", sort=False):
        frames[str(symbol)] = group.reset_index(drop=True)
    return {
        symbol: frames[symbol]
        for symbol in sorted(frames, key=str.casefold)
    }


def _build_shadow_calendar_dates(case: ShadowCase) -> tuple[str, ...]:
    normalized = _normalize_shadow_frame(case.frame)
    return tuple(normalized["trade_date"].dt.strftime("%Y-%m-%d").drop_duplicates().tolist())


def _resolve_shadow_signal_input_mode(case: ShadowCase) -> str:
    if case.uses_fixed_orders:
        return "fixed_orders"
    if case.uses_legacy_trade_function:
        return "legacy_trade_function"
    return "annotated_frame"


def _identity_legacy_trade_function(frame: pd.DataFrame) -> pd.DataFrame:
    return frame


def _build_shadow_run_spec(case: ShadowCase) -> RunSpec:
    calendar_dates = _build_shadow_calendar_dates(case)
    start_date = case.run_spec_start_date or calendar_dates[0]
    end_date = case.run_spec_end_date or calendar_dates[-1]
    return RunSpec(
        start_date=start_date,
        end_date=end_date,
        universe=case.symbols,
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=case.initial_capital,
        sell_cash_settlement_lag=int(case.sell_cash_settlement_lag),
    )


def _build_shadow_market_data(case: ShadowCase) -> MarketDataBundle:
    return MarketDataBundle(
        prices=PricePanel(frames=_build_shadow_price_frames(case)),
        calendar=TradingCalendar(_build_shadow_calendar_dates(case)),
    )


def _build_shadow_signal_adapter(case: ShadowCase) -> LegacySignalAdapter:
    return LegacySignalAdapter(
        legacy_strategy=(
            case.legacy_trade_function
            if case.uses_legacy_trade_function
            else _identity_legacy_trade_function
        )
    )


def _build_shadow_intents(case: ShadowCase) -> tuple[Any, ...]:
    if case.uses_fixed_orders:
        return ()
    adapter = _build_shadow_signal_adapter(case)
    return adapter.generate_intents(
        run_spec=_build_shadow_run_spec(case),
        market_data=_build_shadow_market_data(case),
    )


def _resolve_shadow_signal_direction(intent: Any) -> str:
    metadata = getattr(intent, "metadata", {})
    if isinstance(metadata, Mapping):
        legacy_direction = str(metadata.get("legacy_direction") or "").strip().lower()
        if legacy_direction in {"buy", "sell"}:
            return legacy_direction

    side = getattr(intent, "side", None)
    side_value = getattr(side, "value", side)
    normalized_side = str(side_value or "").strip().lower()
    if normalized_side == "long":
        return "buy"
    if normalized_side == "exit_long":
        return "sell"
    if normalized_side in {"buy", "sell"}:
        return normalized_side
    raise ValueError(f"Unsupported shadow signal intent side={side!r}.")


def _build_shadow_signal_df(case: ShadowCase) -> pd.DataFrame:
    if case.uses_fixed_orders:
        return pd.DataFrame(columns=["trade_date", "stock_code", "direction", "score"])

    intents = _build_shadow_intents(case)
    signal_rows = [
        {
            "trade_date": pd.Timestamp(intent.trade_date),
            "stock_code": str(intent.symbol),
            "direction": _resolve_shadow_signal_direction(intent),
            "score": float(intent.score),
        }
        for intent in intents
    ]
    if not signal_rows:
        return pd.DataFrame(columns=["trade_date", "stock_code", "direction", "score"])
    return pd.DataFrame(signal_rows).sort_values(
        ["trade_date", "stock_code"],
        kind="mergesort",
    ).reset_index(drop=True)


def _build_shadow_broker_price_frames(
    case: ShadowCase,
    *,
    signal_df: pd.DataFrame | None = None,
) -> dict[str, pd.DataFrame]:
    normalized = _normalize_shadow_frame(case.frame)
    if case.uses_fixed_orders:
        return _build_shadow_price_frames(case)

    effective_signal_df = signal_df if signal_df is not None else _build_shadow_signal_df(case)
    direction_map: dict[tuple[pd.Timestamp, str], str] = {}
    score_map: dict[tuple[pd.Timestamp, str], float] = {}
    for row in effective_signal_df.to_dict(orient="records"):
        key = (
            pd.Timestamp(row["trade_date"]).normalize(),
            str(row["stock_code"]).strip(),
        )
        direction_map[key] = str(row["direction"]).strip().lower()
        score_map[key] = float(row["score"])

    broker_frame = normalized.copy()
    direction_values: list[str] = []
    score_values: list[float] = []
    for row in broker_frame.to_dict(orient="records"):
        key = (
            pd.Timestamp(row["trade_date"]).normalize(),
            str(row["stock_code"]).strip(),
        )
        direction_values.append(direction_map.get(key, ""))
        score_values.append(score_map.get(key, 0.0))
    broker_frame["direction"] = direction_values
    broker_frame["score"] = score_values

    frames: dict[str, pd.DataFrame] = {}
    for symbol, group in broker_frame.groupby("stock_code", sort=False):
        frames[str(symbol)] = group.reset_index(drop=True)
    return {
        symbol: frames[symbol]
        for symbol in sorted(frames, key=str.casefold)
    }


def _build_shadow_bar_lookup(case: ShadowCase) -> dict[tuple[str, str], dict[str, Any]]:
    normalized = _normalize_shadow_frame(case.frame)
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    for row in normalized.to_dict(orient="records"):
        symbol = str(row["stock_code"]).strip()
        trade_date = _coerce_trade_date(row.get("trade_date"))
        if trade_date is None:
            continue
        lookup[(symbol, trade_date)] = row
    return lookup


def _fixed_order_sort_key(order: Order) -> tuple[pd.Timestamp, int, str]:
    order_sequence = _coerce_int(order.metadata.get("order_sequence")) or 0
    return (
        pd.Timestamp(order.trade_date),
        int(order_sequence),
        str(order.order_id),
    )


def _sorted_fixed_orders(case: ShadowCase) -> tuple[Order, ...]:
    return tuple(sorted(case.fixed_orders, key=_fixed_order_sort_key))


__all__ = [
    "_build_shadow_bar_lookup",
    "_build_shadow_broker_price_frames",
    "_build_shadow_calendar_dates",
    "_build_shadow_intents",
    "_build_shadow_market_data",
    "_build_shadow_price_frames",
    "_build_shadow_run_spec",
    "_build_shadow_signal_adapter",
    "_build_shadow_signal_df",
    "_fixed_order_sort_key",
    "_identity_legacy_trade_function",
    "_resolve_shadow_signal_direction",
    "_resolve_shadow_signal_input_mode",
    "_sorted_fixed_orders",
]
