from __future__ import annotations

import sys
import time
from dataclasses import dataclass

import pandas as pd

sys.path.insert(0, "src")

from engine_v2 import EngineRequest, RunSpec
from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.api.interleaved_runner import run_backtest_v2_interleaved
from engine_v2.api.runner import run_backtest_v2
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionTiming, Frequency, IntentSide, SignalIntent
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import TopNEqualWeightPortfolioPolicy


REPEATS = 3
SIZES = (20, 40, 80, 160)


@dataclass(slots=True)
class StaticStrategy:
    intents: tuple[SignalIntent, ...]

    def generate_intents(self, *, run_spec, market_data):
        del run_spec, market_data
        return self.intents


def make_request(n: int) -> EngineRequest:
    dates = tuple(pd.bdate_range("2024-01-02", periods=n + 1).strftime("%Y-%m-%d"))
    end_date = dates[n - 1]
    frames = {}
    intents = []
    for i in range(n):
        symbol = f"S{i:04d}.SZ"
        price = 10.0 + i * 0.01
        frames[symbol] = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(dates),
                "stock_code": [symbol] * len(dates),
                "open": [price] * len(dates),
                "high": [price] * len(dates),
                "low": [price] * len(dates),
                "close": [price] * len(dates),
                "volume": [100000.0] * len(dates),
                "ask_price": [price] * len(dates),
                "bid_price": [price] * len(dates),
                "ask_volume": [100000.0] * len(dates),
                "bid_volume": [100000.0] * len(dates),
            }
        )
        intents.append(SignalIntent(dates[i], symbol, IntentSide.LONG, 1.0))
    return EngineRequest(
        run_spec=RunSpec(
            start_date=dates[0],
            end_date=end_date,
            universe=tuple(frames),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000_000.0,
        ),
        strategy=StaticStrategy(tuple(intents)),
        market_data=MarketDataBundle(prices=PricePanel(frames=frames), calendar=TradingCalendar(dates)),
        portfolio_policy=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        execution_policy=LongOnlyNextOpenExecutionPolicy(lot_size=1),
        accounting_policy=LongOnlyAccountingPolicy(),
    )


def timed(fn, n: int):
    best_seconds = float("inf")
    best_result = None
    for _ in range(REPEATS):
        request = make_request(n)
        start = time.perf_counter()
        result = fn(request)
        seconds = time.perf_counter() - start
        if seconds < best_seconds:
            best_seconds = seconds
            best_result = result
    return best_seconds, best_result


def main() -> None:
    for n in SIZES:
        batch_seconds, batch_result = timed(run_backtest_v2, n)
        interleaved_seconds, interleaved_result = timed(run_backtest_v2_interleaved, n)
        assert _order_signature(interleaved_result.orders) == _order_signature(batch_result.orders)
        assert _fill_signature(interleaved_result.fills) == _fill_signature(batch_result.fills)
        assert _ledger_signature(interleaved_result.ledger) == _ledger_signature(batch_result.ledger)
        assert _position_signature(interleaved_result.positions_end) == _position_signature(batch_result.positions_end)
        metadata = interleaved_result.request.metadata
        print(
            "n={n} repeat={repeats} batch_best={batch:.4f}s interleaved_best={interleaved:.4f}s "
            "ratio={ratio:.1f} refresh={refresh} reuse={reuse}".format(
                n=n,
                repeats=REPEATS,
                batch=batch_seconds,
                interleaved=interleaved_seconds,
                ratio=interleaved_seconds / batch_seconds,
                refresh=metadata.get("interleaved_prefix_evaluation_refresh_count"),
                reuse=metadata.get("interleaved_prefix_evaluation_reuse_count"),
            )
        )


def _order_signature(orders) -> tuple[tuple[object, ...], ...]:
    return tuple((order.trade_date, order.symbol, order.side.value, order.quantity) for order in orders)


def _fill_signature(fills) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (fill.trade_date, fill.symbol, fill.side.value, round(float(fill.quantity), 8), round(float(fill.price), 8))
        for fill in fills
    )


def _ledger_signature(ledger) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (
            row.trade_date,
            round(float(row.cash), 8),
            round(float(row.market_value_long), 8),
            round(float(row.market_value_short), 8),
            round(float(row.equity), 8),
            round(float(row.blocked_cash), 8),
        )
        for row in ledger
    )


def _position_signature(positions) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (position.symbol, position.side.value, round(float(position.quantity), 8), round(float(position.cost_basis), 8))
        for position in positions
    )


if __name__ == "__main__":
    main()
