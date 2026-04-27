"""Control-order and GTC shadow case factories for Engine V2 shadow runs."""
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

def _case_legacy_next_open_shared_bar_liquidity_queue_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_shared_bar_liquidity_queue_parity",
        title="Legacy next-open shared bar liquidity queue parity",
        description=(
            "Two fixed buy orders compete for the same symbol's next-open bar liquidity. The first order should "
            "consume queue priority first, the second should partial-fill on the remaining bar pool, and the "
            "repo-local V1 fixed-order bridge should stay parity with V2."
        ),
        comparison_type="expected_parity",
        initial_capital=100.0,
        portfolio_shape="multi_order_shared_bar_liquidity_queue",
        trade_pattern="hold",
        orderbook_shape="open_only_volume_cap",
        max_volume_fraction=0.5,
        fixed_orders=(
            Order(
                order_id="shadow-queue-buy-a1",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=3.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_queue_buy_a1",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="shadow-queue-buy-a2",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=3.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_queue_buy_a2",
                metadata={"order_sequence": 2},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0],
                "high": [10.0, 10.0],
                "low": [10.0, 10.0],
                "close": [10.0, 10.0],
                "volume": [1_000.0, 10.0],
                "direction": ["", ""],
                "score": [0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_resting_priority_queue_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_resting_priority_queue_parity",
        title="Legacy next-open GTC resting-priority queue parity",
        description=(
            "An older pending GTC limit order rests through one failed next-open attempt, then competes with a "
            "later DAY market order on the same execution bar. The older resting order should consume shared "
            "liquidity first, and the later order should keep only the residual volume-cap partial fill."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_queue_priority",
        trade_pattern="gtc_resting_queue",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        max_volume_fraction=0.5,
        fixed_orders=(
            Order(
                order_id="buy-gtc-resting",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_resting_priority",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-day-new",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_later_day_order",
                metadata={"order_sequence": 2},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 11.0, 10.0],
                "high": [10.0, 11.0, 10.0],
                "low": [10.0, 11.0, 10.0],
                "close": [10.0, 11.0, 10.0],
                "volume": [1_000.0, 1_000.0, 10.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_priority_reset_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_priority_reset_parity",
        title="Legacy next-open GTC replace-priority-reset parity",
        description=(
            "A replacement GTC leaf should lose the old queue age. When the symbol finally becomes executable on a "
            "shared-liquidity bar, the older resting demand should fill first, the replacement leaf should only take "
            "the residual size, and the terminal facts should preserve minimal order_replaced + gtc_expired parity."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_priority_reset",
        trade_pattern="gtc_replace_priority_reset",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        max_volume_fraction=0.5,
        fixed_orders=(
            Order(
                order_id="buy-gtc-resting-old",
                trade_date="2024-01-01",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                reason="shadow_gtc_resting_old",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-01",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_replace_root",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_leaf",
                metadata={"order_sequence": 1},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 11.0, 11.0, 10.0],
                "high": [10.0, 11.0, 11.0, 10.0],
                "low": [10.0, 11.0, 11.0, 10.0],
                "close": [10.0, 11.0, 11.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 12.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_cancel_acknowledged_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_cancel_acknowledged_parity",
        title="Legacy next-open GTC cancel-acknowledged parity",
        description=(
            "A pending GTC limit order is cancelled before it can execute. V1 and V2 should both emit the minimal "
            "cancel-acknowledged control event, reject the target order as cancelled, and keep equity unchanged."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_cancel_ack",
        trade_pattern="gtc_cancel_ack",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-cancelled",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_cancel_target",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="cancel-buy-gtc",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-cancelled",
                reason="shadow_gtc_cancel_request",
                metadata={"order_sequence": 2},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 11.0, 10.0],
                "high": [10.0, 11.0, 10.0],
                "low": [10.0, 11.0, 10.0],
                "close": [10.0, 11.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_modify_in_place_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_modify_in_place_parity",
        title="Legacy next-open GTC modify-in-place parity",
        description=(
            "A pending GTC limit order is modified in place before the next-open attempt. V1 and V2 should both "
            "emit the minimal modify-acknowledged control event, preserve the target order id, and keep the "
            "post-modify fill path on the same broker-fact trajectory."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_modify_ack",
        trade_pattern="gtc_modify_in_place",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-target",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_modify_target",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="modify-buy-gtc",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.2,
                modify_target_order_id="buy-gtc-target",
                reason="shadow_gtc_modify_request",
                metadata={"order_sequence": 2},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1_000.0, 3.0, 5.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_modify_then_replace_same_day_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_modify_then_replace_same_day_parity",
        title="Legacy next-open GTC modify-then-replace-same-day parity",
        description=(
            "A pending GTC order is modified and then replaced later on the same trade date after that day's "
            "attempt. V1 and V2 should preserve the same modify-then-replace event order, terminal facts, and "
            "final replacement-leaf fill path."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_modify_replace_crossover",
        trade_pattern="gtc_modify_then_replace_same_day",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_modify_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="modify-buy-gtc-root",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.25,
                modify_target_order_id="buy-gtc-root",
                reason="shadow_gtc_modify_before_replace",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-replacement",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_after_modify",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.2, 10.4],
                "high": [10.0, 10.6, 10.2, 10.4],
                "low": [10.0, 10.6, 10.2, 10.4],
                "close": [10.0, 10.6, 10.2, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_modify_replace_cancel_same_day_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_modify_replace_cancel_same_day_parity",
        title="Legacy next-open GTC modify-replace-cancel-same-day parity",
        description=(
            "A pending GTC order is modified, then replaced, then the new leaf is cancelled later on the same trade "
            "date after that day's attempt. V1 and V2 should preserve the same mixed control-event order and keep "
            "the cancel target on the active replacement leaf."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_modify_replace_cancel_same_day",
        trade_pattern="gtc_modify_replace_cancel_same_day",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_modify_replace_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="modify-buy-gtc-root",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.25,
                modify_target_order_id="buy-gtc-root",
                reason="shadow_gtc_modify_before_replace_cancel",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-replacement",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_before_cancel",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc-replacement",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-replacement",
                reason="shadow_gtc_cancel_new_leaf_after_replace",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.2, 10.4],
                "high": [10.0, 10.6, 10.2, 10.4],
                "low": [10.0, 10.6, 10.2, 10.4],
                "close": [10.0, 10.6, 10.2, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_multi_modify_then_cancel_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_multi_modify_then_cancel_parity",
        title="Legacy next-open GTC multi-modify-then-cancel parity",
        description=(
            "A pending GTC order receives two same-lineage modify revisions across later dates, then a later "
            "same-day cancel after that day's attempt. V1 and V2 should keep the same multi-step fill/event/"
            "rejection trajectory."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_multi_modify_cancel",
        trade_pattern="gtc_multi_modify_then_cancel",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-target",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=12.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_multi_modify_target",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="modify-buy-gtc-1",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=11.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.2,
                modify_target_order_id="buy-gtc-target",
                reason="shadow_gtc_multi_modify_1",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-2",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.3,
                modify_target_order_id="buy-gtc-target",
                reason="shadow_gtc_multi_modify_2",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc",
                trade_date="2024-01-05",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-target",
                reason="shadow_gtc_multi_modify_cancel",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.15, 10.25, 10.4],
                "high": [10.0, 10.0, 10.15, 10.25, 10.4],
                "low": [10.0, 10.0, 10.15, 10.25, 10.4],
                "close": [10.0, 10.0, 10.15, 10.25, 10.4],
                "volume": [1_000.0, 4.0, 3.0, 1.0, 10.0],
                "direction": ["", "", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_multi_replace_chain_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_multi_replace_chain_parity",
        title="Legacy next-open GTC multi-replace-chain parity",
        description=(
            "A pending GTC order is replaced across two later dates. V1 and V2 should keep the same lineage-root, "
            "emit two replace acknowledgements, and only allow the final active leaf to fill."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_multi_replace_chain",
        trade_pattern="gtc_multi_replace_chain",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=12.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_multi_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-mid",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.2,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_multi_replace_mid",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.3,
                replace_target_order_id="buy-gtc-mid",
                reason="shadow_gtc_multi_replace_leaf",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.4, 10.35, 10.25],
                "high": [10.0, 10.4, 10.35, 10.25],
                "low": [10.0, 10.4, 10.35, 10.25],
                "close": [10.0, 10.4, 10.35, 10.25],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity",
        title="Legacy next-open GTC replace-cancel-then-stale-root-rejected parity",
        description=(
            "After a replacement leaf is cancelled, a later control request that still targets the old root should "
            "no longer be treated as stale-ignore. V1 and V2 should both reject it as an inactive control target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_cancel_stale_root_rejected",
        trade_pattern="gtc_replace_cancel_stale_root_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_post_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_leaf_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-stale-root-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_stale_root_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.4],
                "high": [10.0, 10.6, 10.4],
                "low": [10.0, 10.6, 10.4],
                "close": [10.0, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity",
        title="Legacy next-open GTC replace-cancel-then-incompatible-stale-root-replace-rejected parity",
        description=(
            "After a replacement leaf is cancelled, a later replace request that still targets the old root but "
            "uses an incompatible side should reject as an incompatible control target instead of collapsing into "
            "an inactive-target rejection."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_cancel_incompatible_stale_root_replace_rejected",
        trade_pattern="gtc_replace_cancel_incompatible_stale_root_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_terminal_precedence_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_terminal_precedence_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_terminal_precedence_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-stale-root-wrong-side-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.4,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_terminal_precedence_incompatible_replace",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.4],
                "high": [10.0, 10.6, 10.4],
                "low": [10.0, 10.6, 10.4],
                "close": [10.0, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity",
        title="Legacy next-open GTC replace-cancel-then-stale-root-replace-rejected parity",
        description=(
            "After a replacement leaf is cancelled, a later replace request that still targets the old root "
            "should be rejected as an inactive control target instead of being treated like a stale-lineage ignore."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_cancel_stale_root_replace_rejected",
        trade_pattern="gtc_replace_cancel_stale_root_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_post_cancel_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_replace_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_replace_leaf_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-stale-root-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.4,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_stale_root_replace_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.4],
                "high": [10.0, 10.6, 10.4],
                "low": [10.0, 10.6, 10.4],
                "close": [10.0, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at a same-day order that "
            "has not been introduced yet should reject as a future control target instead of collapsing into an "
            "inactive-target rejection."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_future_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-future-resting-order",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-future",
                reason="shadow_gtc_future_target_cancel_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at a same-day order "
            "that has not been introduced yet should reject as a future control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_target_replace_rejected",
        trade_pattern="gtc_post_cancel_future_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_target_replace_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_target_replace_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-future-resting-order",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=5.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.1,
                replace_target_order_id="buy-gtc-future",
                reason="shadow_gtc_future_target_replace_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_replace_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at a same-day order "
            "that has not been introduced yet should reject as a future control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_target_modify_rejected",
        trade_pattern="gtc_post_cancel_future_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_target_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_target_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="modify-future-resting-order",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=5.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.1,
                modify_target_order_id="buy-gtc-future",
                reason="shadow_gtc_future_target_modify_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_modify_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-missing-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at a target order id "
            "that does not exist should reject as a missing control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_missing_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_missing_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_missing_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_missing_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_missing_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-missing-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="missing-gtc-target",
                reason="shadow_gtc_missing_target_cancel_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-missing-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at a target order id "
            "that does not exist should reject as a missing control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_missing_target_replace_rejected",
        trade_pattern="gtc_post_cancel_missing_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_missing_target_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_missing_target_replace_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_missing_target_replace_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-missing-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="missing-gtc-target",
                reason="shadow_gtc_missing_target_replace_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-missing-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at a target order id "
            "that does not exist should reject as a missing control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_missing_target_modify_rejected",
        trade_pattern="gtc_post_cancel_missing_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_missing_target_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_missing_target_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_missing_target_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="modify-missing-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="missing-gtc-target",
                reason="shadow_gtc_missing_target_modify_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-unsupported-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at an existing order "
            "which does not support pending GTC control should reject as an unsupported control target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_unsupported_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_unsupported_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_unsupported_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_unsupported_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_unsupported_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="buy-day-unsupported-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_unsupported_target_day_order",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="cancel-unsupported-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-day-unsupported-target",
                reason="shadow_gtc_unsupported_target_cancel_request",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-unsupported-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at an existing order "
            "which does not support pending GTC control should reject as an unsupported control target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_unsupported_target_modify_rejected",
        trade_pattern="gtc_post_cancel_unsupported_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_unsupported_target_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_unsupported_target_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_unsupported_target_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="buy-day-unsupported-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_unsupported_target_modify_day_order",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="modify-unsupported-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=6.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.1,
                modify_target_order_id="buy-day-unsupported-target",
                reason="shadow_gtc_unsupported_target_modify_request",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-unsupported-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at an existing order "
            "which does not support pending GTC control should reject as an unsupported control target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_unsupported_target_replace_rejected",
        trade_pattern="gtc_post_cancel_unsupported_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_unsupported_target_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_unsupported_target_replace_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_unsupported_target_replace_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="buy-day-unsupported-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_unsupported_target_replace_day_order",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="replace-unsupported-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=6.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.1,
                replace_target_order_id="buy-day-unsupported-target",
                reason="shadow_gtc_unsupported_target_replace_request",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-unsupported-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at a future order "
            "which also does not support pending GTC control should still reject as an unsupported target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_unsupported_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_future_unsupported_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_unsupported_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_unsupported_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_unsupported_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-future-unsupported-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-day-future-unsupported-target",
                reason="shadow_gtc_future_unsupported_target_cancel_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-day-future-unsupported-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_future_unsupported_target_day_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-unsupported-incompatible-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at a future order "
            "which is both unsupported for pending GTC control and side-incompatible should still reject as "
            "an unsupported target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_unsupported_incompatible_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_unsupported_incompatible_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_unsupported_incompatible_cancel_leaf_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-future-unsupported-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-day-future-unsupported-incompatible-target",
                reason="shadow_gtc_future_unsupported_incompatible_cancel_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-day-future-unsupported-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_future_unsupported_incompatible_cancel_day_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-unsupported-incompatible-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at a future order "
            "which is both unsupported for pending GTC control and side-incompatible should still reject as "
            "an unsupported target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected",
        trade_pattern="gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_unsupported_incompatible_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_unsupported_incompatible_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_unsupported_incompatible_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="modify-future-unsupported-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=6.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=9.8,
                modify_target_order_id="buy-day-future-unsupported-incompatible-target",
                reason="shadow_gtc_future_unsupported_incompatible_modify_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-day-future-unsupported-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_future_unsupported_incompatible_modify_day_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-unsupported-incompatible-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at a future order "
            "which is both unsupported for pending GTC control and side-incompatible should still reject as "
            "an unsupported target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected",
        trade_pattern="gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_unsupported_incompatible_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_unsupported_incompatible_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_unsupported_incompatible_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-future-unsupported-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=9.8,
                replace_target_order_id="buy-day-future-unsupported-incompatible-target",
                reason="shadow_gtc_future_unsupported_incompatible_replace_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-day-future-unsupported-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_future_unsupported_incompatible_day_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-incompatible-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at a future pending "
            "GTC order with the wrong side should still reject as a future target instead of an incompatible one."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_incompatible_target_replace_rejected",
        trade_pattern="gtc_post_cancel_future_incompatible_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_incompatible_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_incompatible_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_incompatible_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-future-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=9.8,
                replace_target_order_id="buy-gtc-future-incompatible-target",
                reason="shadow_gtc_future_incompatible_target_replace_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_incompatible_target_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-incompatible-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at a future pending "
            "GTC order with the wrong side should still reject as a future target instead of an incompatible one."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_incompatible_target_modify_rejected",
        trade_pattern="gtc_post_cancel_future_incompatible_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_incompatible_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_incompatible_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_incompatible_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="modify-future-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=9.8,
                modify_target_order_id="buy-gtc-future-incompatible-target",
                reason="shadow_gtc_future_incompatible_modify_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_incompatible_modify_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_modify_residual_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_modify_residual_parity",
        title="Legacy next-open GTC replace-modify-residual parity",
        description=(
            "A replacement leaf is modified after earlier lineage fills already happened. V1 and V2 should keep "
            "the same replace-then-modify event path and continue later fills from lineage-total residual instead "
            "of reopening the leaf at its full modified quantity."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_modify_residual",
        trade_pattern="gtc_replace_modify_residual",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_replace_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_replace_modify_request",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.6, 10.0],
                "high": [10.0, 10.0, 10.0, 10.6, 10.0],
                "low": [10.0, 10.0, 10.0, 10.6, 10.0],
                "close": [10.0, 10.0, 10.0, 10.6, 10.0],
                "volume": [1_000.0, 3.0, 2.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity",
        title="Legacy next-open GTC replace-modify-cancel-then-inactive-leaf-rejected parity",
        description=(
            "After a replacement leaf is modified and then cancelled, a later control request that still targets "
            "that cancelled leaf should be rejected as an inactive control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_modify_cancel_inactive_leaf_rejected",
        trade_pattern="gtc_replace_modify_cancel_inactive_leaf_rejected",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_post_cancel_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_modify_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="modify-cancelled-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_inactive_modify",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1_000.0, 3.0, 2.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity",
        title="Legacy next-open GTC replace-modify-cancel-then-inactive-leaf-replace-rejected parity",
        description=(
            "After a replacement leaf is modified and then cancelled, a later replace request that still targets "
            "that cancelled leaf should be rejected as an inactive control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_modify_cancel_inactive_leaf_replace_rejected",
        trade_pattern="gtc_replace_modify_cancel_inactive_leaf_replace_rejected",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_post_cancel_replace_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_replace_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_replace_modify_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_replace_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="replace-cancelled-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_inactive_replace",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1_000.0, 3.0, 2.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_modify_cancel_residual_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_modify_cancel_residual_parity",
        title="Legacy next-open GTC replace-modify-cancel-residual parity",
        description=(
            "A replacement leaf is modified after earlier lineage fills, then cancelled later on the same trade "
            "date after that day's attempt. V1 and V2 should keep the same replace-then-modify-then-cancel path "
            "and preserve lineage-total residual facts at the cancel terminal branch."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_modify_cancel_residual",
        trade_pattern="gtc_replace_modify_cancel_residual",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_replace_modify_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_modify_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_replace_modify_before_cancel",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_replace_modify_cancel_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1_000.0, 3.0, 2.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_then_cancel_new_leaf_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_then_cancel_new_leaf_parity",
        title="Legacy next-open GTC replace-then-cancel-new-leaf parity",
        description=(
            "A same-day replacement should activate a new pending leaf immediately, and a later same-day cancel "
            "should target that new leaf instead of the old root. V1 and V2 should keep the same lineage/runtime "
            "facts."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_cancel_leaf",
        trade_pattern="gtc_replace_then_cancel_new_leaf",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_replace_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_replace_cancel_leaf_request",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.4],
                "high": [10.0, 10.6, 10.4],
                "low": [10.0, 10.6, 10.4],
                "close": [10.0, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_stale_cancel_ignored_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_stale_cancel_ignored_parity",
        title="Legacy next-open GTC stale-cancel-ignored parity",
        description=(
            "A cancel request that still targets a replaced ancestor should be ignored, not acknowledged. The "
            "active replacement leaf should remain pending and fill later with the same minimal lineage facts in "
            "both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_stale_cancel_ignore",
        trade_pattern="gtc_stale_cancel_ignored",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_stale_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-stale-root",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_cancel_request",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.6, 10.4],
                "high": [10.0, 10.6, 10.6, 10.4],
                "low": [10.0, 10.6, 10.6, 10.4],
                "close": [10.0, 10.6, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_stale_competing_replace_ignored_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_stale_competing_replace_ignored_parity",
        title="Legacy next-open GTC stale-competing-replace-ignored parity",
        description=(
            "When one replacement request already claimed the active leaf, a later same-target competing replace "
            "request should be ignored rather than becoming executable. V1 shadow and V2 should keep the same "
            "single-leaf runtime path."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_stale_competing_replace",
        trade_pattern="gtc_stale_competing_replace_ignored",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_stale_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-mid",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.3,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_mid",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-stale-competitor",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.4,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_competitor",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.35, 10.25],
                "high": [10.0, 10.6, 10.35, 10.25],
                "low": [10.0, 10.6, 10.35, 10.25],
                "close": [10.0, 10.6, 10.35, 10.25],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_stale_modify_ignored_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_stale_modify_ignored_parity",
        title="Legacy next-open GTC stale-modify-ignored parity",
        description=(
            "A modify request that still targets a replaced ancestor should be ignored rather than acknowledged. "
            "The active replacement leaf should keep its quantity and limit-price, then fill later on the same "
            "minimal lineage facts in V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_stale_modify_ignore",
        trade_pattern="gtc_stale_modify_ignored",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_stale_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-stale-root",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.2,
                modify_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_modify_request",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.6, 10.4],
                "high": [10.0, 10.6, 10.6, 10.4],
                "low": [10.0, 10.6, 10.6, 10.4],
                "close": [10.0, 10.6, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


__all__ = [
    "_case_legacy_next_open_gtc_cancel_acknowledged_parity",
    "_case_legacy_next_open_gtc_modify_in_place_parity",
    "_case_legacy_next_open_gtc_modify_replace_cancel_same_day_parity",
    "_case_legacy_next_open_gtc_modify_then_replace_same_day_parity",
    "_case_legacy_next_open_gtc_multi_modify_then_cancel_parity",
    "_case_legacy_next_open_gtc_multi_replace_chain_parity",
    "_case_legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity",
    "_case_legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity",
    "_case_legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity",
    "_case_legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity",
    "_case_legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity",
    "_case_legacy_next_open_gtc_replace_modify_cancel_residual_parity",
    "_case_legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity",
    "_case_legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity",
    "_case_legacy_next_open_gtc_replace_modify_residual_parity",
    "_case_legacy_next_open_gtc_replace_priority_reset_parity",
    "_case_legacy_next_open_gtc_replace_then_cancel_new_leaf_parity",
    "_case_legacy_next_open_gtc_resting_priority_queue_parity",
    "_case_legacy_next_open_gtc_stale_cancel_ignored_parity",
    "_case_legacy_next_open_gtc_stale_competing_replace_ignored_parity",
    "_case_legacy_next_open_gtc_stale_modify_ignored_parity",
    "_case_legacy_next_open_shared_bar_liquidity_queue_parity",
]
