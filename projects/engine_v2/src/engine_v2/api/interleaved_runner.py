"""Interleaved Engine V2 runner.

This runner keeps the existing batch strategy/execution/accounting policies,
but calls portfolio construction one trading day at a time with context derived
from the latest authoritative execution/accounting prefix.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import groupby
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.data.bundle import (
    BenchmarkSeries,
    CorporateActions,
    MarketDataBundle,
    PricePanel,
    TradingCalendar,
    UniverseInfo,
)
from engine_v2.domain.cashflow import PendingCashBucket
from engine_v2.domain.enums import ExecutionTiming, Frequency, TimeInForce
from engine_v2.domain.intents import IntentLike
from engine_v2.domain.orders import Order
from engine_v2.domain.rejections import OrderRejection
from engine_v2.domain.snapshots import DailyLedgerSnapshot
from engine_v2.portfolio.context import PortfolioContext

from .models import EngineRequest, RunResult, RunSpec
from .pipeline import (
    PipelineEvaluation,
    build_run_id,
    build_run_result,
    evaluate_orders,
    normalize_portfolio_output,
)


def run_backtest_v2_interleaved(request: EngineRequest) -> RunResult:
    """Execute V2 with daily portfolio construction and ledger-fed context."""

    _validate_interleaved_request(request)
    intents = tuple(
        sorted(
            request.strategy.generate_intents(
                run_spec=request.run_spec,
                market_data=request.market_data,
            ),
            key=_intent_sort_key,
        )
    )
    intents_by_date = _group_intents_by_date(intents)
    trade_dates = _resolve_run_trade_dates(request=request)
    orders: list[Order] = []
    portfolio_rejections: list[OrderRejection] = []
    prefix_cache = _PrefixEvaluationCache()

    for trade_date in trade_dates:
        context = _build_context_for_date(
            request=request,
            trade_date=trade_date,
            orders=orders,
            portfolio_rejections=portfolio_rejections,
            prefix_cache=prefix_cache,
        )
        day_intents = intents_by_date.get(trade_date, ())
        portfolio_output = request.portfolio_policy.build_orders(intents=day_intents, context=context)
        portfolio_result = normalize_portfolio_output(portfolio_output)
        orders.extend(portfolio_result.orders)
        portfolio_rejections.extend(portfolio_result.rejections)

    final_evaluation = evaluate_orders(
        request,
        orders=tuple(orders),
        portfolio_rejections=tuple(portfolio_rejections),
    )
    return build_run_result(
        _with_interleaved_run_metadata(request, prefix_cache=prefix_cache),
        run_id=build_run_id(request, prefix="engine_v2_interleaved"),
        intents=intents,
        orders=tuple(orders),
        evaluation=final_evaluation,
    )


def _validate_interleaved_request(request: EngineRequest) -> None:
    if request.run_spec.frequency is not Frequency.DAILY:
        raise InvalidEngineRequestError("run_backtest_v2_interleaved currently supports frequency=DAILY only.")
    if request.run_spec.execution_timing is not ExecutionTiming.NEXT_OPEN:
        raise InvalidEngineRequestError("run_backtest_v2_interleaved currently supports execution_timing=NEXT_OPEN only.")
    if not request.market_data.calendar.trade_dates:
        raise InvalidEngineRequestError("run_backtest_v2_interleaved requires market_data.calendar.trade_dates.")


def _build_context_for_date(
    *,
    request: EngineRequest,
    trade_date: str,
    orders: Sequence[Order],
    portfolio_rejections: Sequence[OrderRejection],
    prefix_cache: "_PrefixEvaluationCache",
) -> PortfolioContext:
    prefix_evaluation = _evaluate_prefix_for_context(
        request=request,
        trade_date=trade_date,
        orders=orders,
        portfolio_rejections=portfolio_rejections,
        prefix_cache=prefix_cache,
    )
    snapshot = _latest_snapshot(prefix_evaluation.ledger)
    cash = request.run_spec.initial_cash if snapshot is None else float(snapshot.available_cash)
    return PortfolioContext(
        run_spec=request.run_spec,
        market_data=request.market_data,
        existing_positions=prefix_evaluation.positions_end,
        cash=cash,
        equity=request.run_spec.initial_cash if snapshot is None else float(snapshot.equity),
        pending_proceeds=_pending_buckets_from_snapshot(snapshot),
        margin_headroom=None if snapshot is None else float(snapshot.margin_headroom),
        margin_debt=0.0 if snapshot is None else float(snapshot.margin_loan),
        metadata={
            "runner_mode": "interleaved",
            "context_trade_date": trade_date,
            "context_source": "execution_accounting_prefix",
            "context_prefix_evaluation_reused": bool(prefix_cache.last_reused),
            "context_prefix_evaluation_refresh_count": int(prefix_cache.refresh_count),
            "context_prefix_evaluation_reuse_count": int(prefix_cache.reuse_count),
            "context_order_count": len(orders),
            "context_fill_count": len(prefix_evaluation.fills),
            "context_rejection_count": len(prefix_evaluation.rejections),
            **_snapshot_metadata(snapshot),
        },
    )


@dataclass(slots=True)
class _PrefixEvaluationCache:
    order_count: int = -1
    portfolio_rejection_count: int = -1
    trade_date: str = ""
    evaluation: PipelineEvaluation | None = None
    refresh_count: int = 0
    reuse_count: int = 0
    last_reused: bool = False


def _evaluate_prefix_for_context(
    *,
    request: EngineRequest,
    trade_date: str,
    orders: Sequence[Order],
    portfolio_rejections: Sequence[OrderRejection],
    prefix_cache: _PrefixEvaluationCache,
) -> PipelineEvaluation:
    if (
        prefix_cache.evaluation is not None
        and prefix_cache.order_count == len(orders)
        and prefix_cache.portfolio_rejection_count == len(portfolio_rejections)
        and _can_reuse_prefix_evaluation(prefix_cache.evaluation, orders=orders)
    ):
        prefix_cache.trade_date = trade_date
        prefix_cache.reuse_count += 1
        prefix_cache.last_reused = True
        return prefix_cache.evaluation

    prefix_symbols = _resolve_prefix_symbols(
        request=request,
        orders=orders,
        portfolio_rejections=portfolio_rejections,
        previous_evaluation=prefix_cache.evaluation,
    )
    prefix_market_data = _truncate_market_data(
        request.market_data,
        end_date=trade_date,
        symbols=prefix_symbols,
    )
    prefix_run_spec = _truncate_run_spec(request.run_spec, end_date=trade_date)
    evaluation = _evaluate_prefix(
        request=request,
        orders=orders,
        portfolio_rejections=portfolio_rejections,
        market_data=prefix_market_data,
        run_spec=prefix_run_spec,
    )
    prefix_cache.order_count = len(orders)
    prefix_cache.portfolio_rejection_count = len(portfolio_rejections)
    prefix_cache.trade_date = trade_date
    prefix_cache.evaluation = evaluation
    prefix_cache.refresh_count += 1
    prefix_cache.last_reused = False
    return evaluation


def _can_reuse_prefix_evaluation(
    evaluation: PipelineEvaluation,
    *,
    orders: Sequence[Order],
) -> bool:
    if any(order.tif is TimeInForce.GTC for order in orders):
        return False
    snapshot = _latest_snapshot(evaluation.ledger)
    if snapshot is None:
        return True
    if abs(float(snapshot.blocked_cash)) > 1e-9:
        return False
    if abs(float(snapshot.pending_proceeds)) > 1e-9:
        return False
    if abs(float(snapshot.margin_loan)) > 1e-9:
        return False
    return all(str(getattr(position.side, "value", position.side)).lower() == "long" for position in evaluation.positions_end)


def _evaluate_prefix(
    *,
    request: EngineRequest,
    orders: Sequence[Order],
    portfolio_rejections: Sequence[OrderRejection],
    market_data: MarketDataBundle,
    run_spec: RunSpec,
) -> PipelineEvaluation:
    return evaluate_orders(
        request,
        orders=tuple(orders),
        portfolio_rejections=tuple(portfolio_rejections),
        market_data=market_data,
        run_spec=run_spec,
    )


def _with_interleaved_run_metadata(
    request: EngineRequest,
    *,
    prefix_cache: "_PrefixEvaluationCache",
) -> EngineRequest:
    return replace(
        request,
        metadata={
            **dict(request.metadata),
            "interleaved_prefix_evaluation_refresh_count": int(prefix_cache.refresh_count),
            "interleaved_prefix_evaluation_reuse_count": int(prefix_cache.reuse_count),
        },
    )


def _group_intents_by_date(intents: Sequence[IntentLike]) -> dict[str, tuple[IntentLike, ...]]:
    grouped: dict[str, tuple[IntentLike, ...]] = {}
    for trade_date, rows in groupby(sorted(intents, key=_intent_sort_key), key=lambda item: str(item.trade_date)):
        grouped[trade_date] = tuple(rows)
    return grouped


def _resolve_run_trade_dates(*, request: EngineRequest) -> tuple[str, ...]:
    dates = pd.to_datetime(list(request.market_data.calendar.trade_dates), errors="raise")
    start = pd.Timestamp(request.run_spec.start_date)
    end = pd.Timestamp(request.run_spec.end_date)
    return tuple(
        pd.Timestamp(value).strftime("%Y-%m-%d")
        for value in sorted(dates[(dates >= start) & (dates <= end)])
    )


def _truncate_run_spec(run_spec: RunSpec, *, end_date: str) -> RunSpec:
    return replace(run_spec, end_date=end_date)


def _resolve_prefix_symbols(
    *,
    request: EngineRequest,
    orders: Sequence[Order],
    portfolio_rejections: Sequence[OrderRejection],
    previous_evaluation: PipelineEvaluation | None,
) -> tuple[str, ...]:
    symbols: set[str] = set()
    symbols.update(str(order.symbol) for order in orders if str(order.symbol).strip())
    symbols.update(str(rejection.symbol) for rejection in portfolio_rejections if str(rejection.symbol).strip())
    if previous_evaluation is not None:
        symbols.update(str(fill.symbol) for fill in previous_evaluation.fills if str(fill.symbol).strip())
        symbols.update(str(position.symbol) for position in previous_evaluation.positions_end if str(position.symbol).strip())
    return tuple(sorted(symbols, key=str.casefold))


def _truncate_market_data(
    market_data: MarketDataBundle,
    *,
    end_date: str,
    symbols: Sequence[str] | None = None,
) -> MarketDataBundle:
    return MarketDataBundle(
        prices=PricePanel(frames=_truncate_price_frames(market_data.prices.frames, end_date=end_date, symbols=symbols)),
        calendar=TradingCalendar(_truncate_trade_dates(market_data.calendar.trade_dates, end_date=end_date)),
        universe_info=_truncate_universe_info(market_data.universe_info, symbols=symbols),
        benchmark=_truncate_benchmark(market_data.benchmark, end_date=end_date),
        corporate_actions=_truncate_corporate_actions(
            market_data.corporate_actions,
            end_date=end_date,
            symbols=symbols,
        ),
    )


def _truncate_price_frames(
    frames: Mapping[str, Any],
    *,
    end_date: str,
    symbols: Sequence[str] | None = None,
) -> dict[str, Any]:
    truncated: dict[str, Any] = {}
    end = pd.Timestamp(end_date)
    symbol_filter = _symbol_filter(symbols)
    for symbol in sorted(frames, key=str.casefold):
        if symbol_filter is not None and str(symbol) not in symbol_filter:
            continue
        frame = frames[symbol]
        if not isinstance(frame, pd.DataFrame) or "trade_date" not in frame.columns:
            truncated[symbol] = frame
            continue
        normalized = frame.copy()
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
        normalized = normalized.loc[normalized["trade_date"] <= end]
        truncated[symbol] = normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    return truncated


def _truncate_trade_dates(trade_dates: Sequence[str], *, end_date: str) -> tuple[str, ...]:
    end = pd.Timestamp(end_date)
    dates = pd.to_datetime(list(trade_dates), errors="raise")
    return tuple(pd.Timestamp(value).strftime("%Y-%m-%d") for value in sorted(dates[dates <= end]))


def _truncate_universe_info(
    universe_info: UniverseInfo | None,
    *,
    symbols: Sequence[str] | None = None,
) -> UniverseInfo | None:
    if universe_info is None:
        return None
    symbol_filter = _symbol_filter(symbols)
    resolved_symbols = (
        tuple(symbol for symbol in universe_info.symbols if symbol in symbol_filter)
        if symbol_filter is not None
        else tuple(universe_info.symbols)
    )
    return UniverseInfo(
        symbols=tuple(sorted(resolved_symbols, key=str.casefold)),
        metadata=universe_info.metadata,
    )


def _truncate_benchmark(benchmark: BenchmarkSeries | None, *, end_date: str) -> BenchmarkSeries | None:
    if benchmark is None or benchmark.values is None:
        return benchmark
    values = benchmark.values
    if not isinstance(values, pd.DataFrame) or "trade_date" not in values.columns:
        return benchmark
    normalized = values.copy()
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
    normalized = normalized.loc[normalized["trade_date"] <= pd.Timestamp(end_date)]
    return BenchmarkSeries(values=normalized.sort_values("trade_date", kind="mergesort").reset_index(drop=True))


def _truncate_corporate_actions(
    corporate_actions: CorporateActions | None,
    *,
    end_date: str,
    symbols: Sequence[str] | None = None,
) -> CorporateActions | None:
    if corporate_actions is None:
        return None
    events: dict[str, Any] = {}
    symbol_filter = _symbol_filter(symbols)
    for key in sorted(corporate_actions.events, key=str.casefold):
        value = corporate_actions.events[key]
        if isinstance(value, pd.DataFrame) and (date_column := _event_date_column(value)) is not None:
            normalized = _truncate_event_frame(value, end_date=end_date, date_column=date_column)
            normalized = _filter_symbol_frame(normalized, symbol_filter=symbol_filter)
            events[key] = normalized.sort_values(date_column, kind="mergesort").reset_index(drop=True)
        elif isinstance(value, pd.DataFrame):
            events[key] = _filter_symbol_frame(value.copy(), symbol_filter=symbol_filter).reset_index(drop=True)
        else:
            events[key] = value
    return CorporateActions(events=events)


def _event_date_column(frame: pd.DataFrame) -> str | None:
    for column in ("trade_date", "effective_date"):
        if column in frame.columns:
            return column
    return None


def _truncate_event_frame(frame: pd.DataFrame, *, end_date: str, date_column: str) -> pd.DataFrame:
    normalized = frame.copy()
    normalized[date_column] = pd.to_datetime(normalized[date_column], errors="raise")
    return normalized.loc[normalized[date_column] <= pd.Timestamp(end_date)]


def _symbol_filter(symbols: Sequence[str] | None) -> frozenset[str] | None:
    if symbols is None:
        return None
    return frozenset(str(symbol) for symbol in symbols if str(symbol).strip())


def _filter_symbol_frame(frame: pd.DataFrame, *, symbol_filter: frozenset[str] | None) -> pd.DataFrame:
    if symbol_filter is None:
        return frame
    for column in ("symbol", "stock_code"):
        if column in frame.columns:
            return frame.loc[frame[column].astype(str).isin(symbol_filter)].copy()
    return frame


def _latest_snapshot(ledger: Sequence[DailyLedgerSnapshot]) -> DailyLedgerSnapshot | None:
    if not ledger:
        return None
    return sorted(ledger, key=lambda item: item.trade_date)[-1]


def _pending_buckets_from_snapshot(snapshot: DailyLedgerSnapshot | None) -> tuple[PendingCashBucket, ...]:
    if snapshot is None or snapshot.pending_proceeds <= 0:
        return ()
    return (
        PendingCashBucket(
            release_date=snapshot.trade_date,
            amount=float(snapshot.pending_proceeds),
        ),
    )


def _snapshot_metadata(snapshot: DailyLedgerSnapshot | None) -> dict[str, object]:
    if snapshot is None:
        return {"context_has_ledger_snapshot": False}
    return {
        "context_has_ledger_snapshot": True,
        "context_ledger_trade_date": snapshot.trade_date,
        "context_ledger_cash": float(snapshot.cash),
        "context_ledger_equity": float(snapshot.equity),
        "context_ledger_available_cash": float(snapshot.available_cash),
        "context_ledger_pending_proceeds": float(snapshot.pending_proceeds),
        "context_ledger_buying_power": float(snapshot.buying_power),
        "context_ledger_margin_loan": float(snapshot.margin_loan),
        "context_ledger_margin_headroom": float(snapshot.margin_headroom),
    }


def _intent_sort_key(intent: IntentLike) -> tuple[str, str, str, float]:
    side = getattr(intent, "side", None)
    return (
        str(getattr(intent, "trade_date", "")),
        str(getattr(intent, "symbol", "")),
        str(getattr(side, "value", side) or ""),
        -float(getattr(intent, "score", 0.0) or 0.0),
    )


__all__ = ["run_backtest_v2_interleaved"]
