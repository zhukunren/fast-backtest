"""Repo-local V1 bridge helpers for Engine V2 shadow runs."""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2.adapters.shadow_case_registry import (
    _build_shadow_bar_lookup,
    _build_shadow_broker_price_frames,
    _build_shadow_calendar_dates,
    _build_shadow_materialized_orders,
    _build_shadow_market_data,
    _build_shadow_signal_df,
    _fixed_order_sort_key,
    _sorted_fixed_orders,
)
from engine_v2.adapters.shadow_contracts import (
    ShadowCase,
    _coerce_int,
    _coerce_trade_date,
    _normalize_shadow_frame,
)
from engine_v2.adapters.shadow_utils import (
    PROJECT_ROOT,
    _coerce_numeric,
    _ensure_repo_root_on_sys_path,
    _frame_to_records,
    _serialize_v1_curve,
    _to_jsonable,
)
from engine_v2.domain import ExecutionSide, Order, OrderType, TimeInForce


@dataclass(slots=True)
class _FixedShadowPendingOrder:
    order: Order
    requested_quantity: int
    remaining_quantity: int
    next_execution_index: int | None
    priority_trade_date: str
    priority_sequence: int
    lineage_root_order_id: str


def _resolve_shadow_next_execution_date(*, order_trade_date: str, calendar_dates: Sequence[str]) -> str | None:
    order_timestamp = pd.Timestamp(order_trade_date)
    for trade_date in calendar_dates:
        if pd.Timestamp(trade_date) > order_timestamp:
            return trade_date
    return None


def _coerce_fixed_order_quantity(quantity: float, *, order_id: str) -> int:
    numeric_quantity = float(quantity)
    rounded_quantity = int(round(numeric_quantity))
    if rounded_quantity <= 0 or not math.isclose(numeric_quantity, rounded_quantity, abs_tol=1e-12):
        raise ValueError(
            f"Repo-local fixed-order V1 bridge currently requires positive whole-share quantities. "
            f"order_id={order_id!r} quantity={quantity!r}."
        )
    return rounded_quantity


def _resolve_fixed_order_bar_liquidity(
    *,
    case: ShadowCase,
    bar_lookup: Mapping[tuple[str, str], Mapping[str, Any]],
    symbol: str,
    execution_trade_date: str,
) -> int | None:
    bar = bar_lookup.get((symbol, execution_trade_date))
    if bar is None:
        return None
    bar_volume = _coerce_numeric(bar.get("volume"))
    if bar_volume is None:
        return None
    return max(int(math.floor(float(bar_volume) * float(case.max_volume_fraction))), 0)


def _build_v1_bridge_payload(
    *,
    case: ShadowCase,
    trade_records: Sequence[Mapping[str, Any]],
    curve_records: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    fills = _derive_v1_fills(
        case=case,
        trade_records=trade_records,
        curve_records=curve_records,
    )
    return {
        "orders": _derive_v1_orders_from_fills(fills),
        "fills": fills,
        "events": [],
        "rejections": [],
        "ledger": _derive_v1_ledger(curve_records),
    }


def _derive_v1_fills(
    *,
    case: ShadowCase,
    trade_records: Sequence[Mapping[str, Any]],
    curve_records: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    fills: list[dict[str, Any]] = []
    open_quantity: float | None = None
    fill_sequence = 1
    for trade_index, trade in enumerate(trade_records, start=1):
        buy_date = _coerce_trade_date(trade.get("买入日"))
        buy_price = _coerce_numeric(trade.get("买入价"))
        if buy_date is not None and buy_price is not None:
            buy_quantity = _derive_v1_buy_quantity(
                case=case,
                curve_records=curve_records,
                buy_date=buy_date,
                buy_price=buy_price,
            )
            open_quantity = buy_quantity
            fills.append(
                {
                    "fill_id": f"v1:{case.case_id}:{fill_sequence:04d}:fill",
                    "order_id": f"v1:{case.case_id}:{trade_index:04d}:buy_order",
                    "trade_date": buy_date,
                    "symbol": case.symbol,
                    "side": "buy",
                    "quantity": buy_quantity,
                    "price": buy_price,
                    "metadata": {
                        "source": "repo_local_v1_bridge",
                        "legacy_reason": _to_jsonable(trade.get("买入原因")),
                    },
                }
            )
            fill_sequence += 1

        sell_reason = str(trade.get("卖出原因") or "").strip().lower()
        if sell_reason == "final_exit":
            continue
        sell_date = _coerce_trade_date(trade.get("卖出日"))
        sell_price = _coerce_numeric(trade.get("卖出价"))
        if sell_date is not None and sell_price is not None and open_quantity is not None:
            fills.append(
                {
                    "fill_id": f"v1:{case.case_id}:{fill_sequence:04d}:fill",
                    "order_id": f"v1:{case.case_id}:{trade_index:04d}:sell_order",
                    "trade_date": sell_date,
                    "symbol": case.symbol,
                    "side": "sell",
                    "quantity": open_quantity,
                    "price": sell_price,
                    "metadata": {
                        "source": "repo_local_v1_bridge",
                        "legacy_reason": _to_jsonable(trade.get("卖出原因")),
                    },
                }
            )
            fill_sequence += 1
            open_quantity = None
    return fills


def _derive_v1_buy_quantity(
    *,
    case: ShadowCase,
    curve_records: Sequence[Mapping[str, Any]],
    buy_date: str,
    buy_price: float,
) -> float:
    if math.isclose(buy_price, 0.0, abs_tol=1e-12):
        return 0.0
    buy_timestamp = pd.Timestamp(buy_date)
    previous_equity = float(case.initial_capital)
    for row in curve_records:
        trade_date = _coerce_trade_date(row.get("trade_date"))
        if trade_date is None:
            continue
        if pd.Timestamp(trade_date) >= buy_timestamp:
            break
        equity = _coerce_numeric(row.get("equity"))
        if equity is not None:
            previous_equity = equity
    return float(previous_equity / buy_price)


def _derive_v1_orders_from_fills(fills: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = []
    for fill in fills:
        quantity = _coerce_numeric(fill.get("quantity"))
        orders.append(
            {
                "order_id": fill.get("order_id"),
                "trade_date": fill.get("trade_date"),
                "symbol": fill.get("symbol"),
                "side": fill.get("side"),
                "quantity": quantity,
                "requested_quantity": quantity,
                "filled_quantity": quantity,
                "status": "filled",
                "order_type": "market",
                "tif": "day",
                "reason": "repo_local_v1_bridge",
                "metadata": {
                    "source_fill_id": fill.get("fill_id"),
                    "source": "repo_local_v1_bridge",
                },
            }
        )
    return orders


def _derive_v1_ledger(curve_records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    ledger: list[dict[str, Any]] = []
    for row in curve_records:
        trade_date = _coerce_trade_date(row.get("trade_date"))
        equity = _coerce_numeric(row.get("equity")) or 0.0
        position = _coerce_numeric(row.get("position")) or 0.0
        is_invested = not math.isclose(float(position), 0.0, abs_tol=1e-12)
        ledger.append(
            {
                "trade_date": trade_date,
                "equity": equity,
                "cash": 0.0 if is_invested else equity,
                "market_value_long": equity if is_invested else 0.0,
                "position": position,
            }
        )
    return ledger


def _build_signal_passthrough_orders(case: ShadowCase) -> tuple[Order, ...]:
    return _build_shadow_materialized_orders(case, portfolio_policy_mode="signal_passthrough")


def _run_v1_signal_hint_fixed_order_case(*, case: ShadowCase) -> dict[str, Any]:
    fixed_order_case = replace(
        case,
        fixed_orders=_build_signal_passthrough_orders(case),
        legacy_trade_function=None,
        portfolio_policy_mode="top_n_equal_weight",
        v1_bridge_mode="auto",
    )
    return _run_v1_fixed_order_case(case=fixed_order_case)


def _run_v1_case(*, case: ShadowCase) -> dict[str, Any]:
    if case.v1_bridge_mode == "fixed_orders_from_signal_hints":
        return _run_v1_signal_hint_fixed_order_case(case=case)
    if case.uses_fixed_orders:
        return _run_v1_fixed_order_case(case=case)
    if case.is_multi_symbol:
        return _run_v1_broker_case(case=case)

    signal_df: pd.DataFrame | None = None
    if case.uses_legacy_trade_function:
        signal_df = _build_shadow_signal_df(case)
    return _run_v1_single_symbol_case(case=case, signal_df=signal_df)


def _run_v1_single_symbol_case(
    *,
    case: ShadowCase,
    signal_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    # Single-symbol legacy trade_function cases need rebuilt effective signals,
    # but they must still preserve the old backtest_results signal-close exit semantics.
    single_symbol_signal_df: pd.DataFrame | None = None
    if signal_df is not None:
        single_symbol_signal_df = signal_df.loc[:, ["trade_date", "direction"]].copy()

    _ensure_repo_root_on_sys_path()
    from backtest.engine_metrics import backtest_results
    from core.execution_policy import ExecutionPolicy

    normalized = _normalize_shadow_frame(case.frame)
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    metrics, trades_df, equity_curve = backtest_results(
        normalized,
        initial_capital=case.initial_capital,
        stock_code=case.symbols[0],
        signal_df=single_symbol_signal_df,
        execution_policy=policy,
        return_details=True,
    )
    curve_records = _serialize_v1_curve(equity_curve)
    trade_records = _frame_to_records(trades_df)
    bridge_payload = _build_v1_bridge_payload(
        case=case,
        trade_records=trade_records,
        curve_records=curve_records,
    )
    end_equity = float(curve_records[-1]["equity"]) if curve_records else float(case.initial_capital)
    return {
        "engine": "v1",
        "summary": {
            "total_return": _coerce_numeric(metrics.get("累计收益率")),
            "end_equity": end_equity,
            "max_drawdown": _coerce_numeric(metrics.get("最大回撤")),
            "trade_count": _coerce_int(metrics.get("交易笔数")),
            "win_rate": _coerce_numeric(metrics.get("胜率")),
            "curve_point_count": int(len(curve_records)),
        },
        "metrics": _to_jsonable(metrics),
        "trades": trade_records,
        "curve": curve_records,
        "orders": bridge_payload["orders"],
        "fills": bridge_payload["fills"],
        "events": bridge_payload["events"],
        "rejections": bridge_payload["rejections"],
        "ledger": bridge_payload["ledger"],
    }


def _fixed_shadow_pending_sort_key(state: _FixedShadowPendingOrder) -> tuple[pd.Timestamp, int, str]:
    return (
        pd.Timestamp(state.priority_trade_date),
        int(state.priority_sequence),
        str(state.order.order_id),
    )


def _is_fixed_shadow_replace_request(order: Order) -> bool:
    return order.replace_target_order_id is not None


def _is_fixed_shadow_cancel_request(order: Order) -> bool:
    return order.cancel_target_order_id is not None


def _is_fixed_shadow_modify_request(order: Order) -> bool:
    return order.modify_target_order_id is not None


def _is_fixed_shadow_gtc_limit_order(order: Order) -> bool:
    return order.tif is TimeInForce.GTC and order.order_type is OrderType.LIMIT


def _can_fixed_shadow_order_execute(*, order: Order, exec_price: float) -> bool:
    if order.order_type is OrderType.MARKET:
        return True
    if order.order_type is not OrderType.LIMIT or order.limit_price is None:
        return False
    if order.side is ExecutionSide.BUY:
        return float(exec_price) <= float(order.limit_price)
    if order.side is ExecutionSide.SELL:
        return float(exec_price) >= float(order.limit_price)
    return False


def _next_calendar_index(current_index: int, calendar_dates: Sequence[str]) -> int | None:
    next_index = int(current_index) + 1
    return next_index if next_index < len(calendar_dates) else None


def _build_fixed_shadow_event(
    *,
    event_sequence: int,
    order: Order,
    event_type: str,
    target_order_id: str,
    extra_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "source": "repo_local_v1_fixed_order_bridge",
        "target_order_id": target_order_id,
    }
    if extra_metadata:
        metadata.update({str(key): value for key, value in extra_metadata.items()})
    return {
        "event_id": f"v1:fixed:{event_sequence:04d}:event",
        "event_type": event_type,
        "order_id": order.order_id,
        "trade_date": order.trade_date,
        "symbol": order.symbol,
        "side": order.side.value,
        "metadata": metadata,
    }


def _fixed_shadow_control_action_kind(order: Order) -> str:
    if _is_fixed_shadow_cancel_request(order):
        return "cancel"
    if _is_fixed_shadow_replace_request(order):
        return "replace"
    if _is_fixed_shadow_modify_request(order):
        return "modify"
    raise ValueError(f"Order {order.order_id!r} is not a fixed-shadow control request.")


def _build_fixed_shadow_invalid_control_rejection(
    *,
    rejection_sequence: int,
    order: Order,
    target_order_id: str,
    reason_code: str = "invalid_control_target",
    target_lookup_status: str,
    target_order: Order | None,
) -> dict[str, Any]:
    action_kind = _fixed_shadow_control_action_kind(order)
    action_label = {
        "cancel": "Cancel",
        "replace": "Replace",
        "modify": "Modify",
    }[action_kind]
    if reason_code == "incompatible_control_target":
        message = f"{action_label} request targeted a pending GTC order with incompatible symbol/side."
    elif target_lookup_status == "missing_target":
        message = f"{action_label} request referenced a target order that does not exist."
    elif target_lookup_status == "unsupported_target":
        message = f"{action_label} request targeted an order that does not support pending GTC control."
    elif target_lookup_status == "future_target":
        message = f"{action_label} request targeted an order that was not yet active at the action timestamp."
    else:
        message = f"{action_label} request targeted an inactive pending GTC order."
    queue_sequence = _coerce_int(order.metadata.get("order_sequence")) or 0
    metadata: dict[str, Any] = {
        "source": "repo_local_v1_fixed_order_bridge",
        "control_action_kind": action_kind,
        "control_scope": "pending_gtc",
        "control_action_order_id": order.order_id,
        "control_action_trade_date": order.trade_date,
        "control_action_sequence": queue_sequence,
        "queue_sequence": queue_sequence,
        "target_order_id": target_order_id,
        "target_lookup_status": target_lookup_status,
    }
    if order.cancel_target_order_id is not None:
        metadata["cancel_target_order_id"] = order.cancel_target_order_id
    if order.replace_target_order_id is not None:
        metadata["replace_target_order_id"] = order.replace_target_order_id
    if order.modify_target_order_id is not None:
        metadata["modify_target_order_id"] = order.modify_target_order_id
    if target_order is not None:
        metadata.update(
            {
                "target_trade_date": target_order.trade_date,
                "target_symbol": target_order.symbol,
                "target_side": target_order.side.value,
                "target_order_type": target_order.order_type.value,
                "target_time_in_force": target_order.tif.value,
            }
        )
    return {
        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
        "order_id": order.order_id,
        "stage": "execution",
        "trade_date": order.trade_date,
        "symbol": order.symbol,
        "side": order.side.value,
        "requested_quantity": float(order.quantity),
        "reason_code": reason_code,
        "message": message,
        "metadata": metadata,
    }


def _fixed_shadow_control_target_is_compatible(*, order: Order, target_order: Order) -> bool:
    return target_order.symbol == order.symbol and target_order.side is order.side


def _classify_fixed_shadow_control_target(
    *,
    order: Order,
    target_order_id: str,
    order_by_id: Mapping[str, Order],
    active_pending_orders: Mapping[str, _FixedShadowPendingOrder],
) -> tuple[str, Order | None, _FixedShadowPendingOrder | None]:
    target_order = order_by_id.get(target_order_id)
    if target_order is None:
        return "missing_target", None, None
    if not _is_fixed_shadow_gtc_limit_order(target_order):
        return "unsupported_target", target_order, None
    if _fixed_order_sort_key(target_order) > _fixed_order_sort_key(order):
        return "future_target", target_order, None
    if not _fixed_shadow_control_target_is_compatible(order=order, target_order=target_order):
        return "incompatible_target", target_order, None
    target_state = active_pending_orders.get(target_order_id)
    if target_state is None:
        return "inactive_target", target_order, None
    return "active_target", target_order, target_state


def _build_fixed_shadow_pending_state(
    *,
    case: ShadowCase,
    order: Order,
    current_index: int,
    calendar_dates: Sequence[str],
    scheduled_execution_trade_date_by_order_id: dict[str, str | None],
    lineage_root_order_id: str | None = None,
) -> _FixedShadowPendingOrder:
    next_execution_index = _next_calendar_index(current_index, calendar_dates)
    if next_execution_index is None:
        raise ValueError(
            f"Shadow fixed-order case {case.case_id!r} has no next-open execution date for order_id={order.order_id!r}."
        )
    scheduled_execution_trade_date_by_order_id.setdefault(order.order_id, calendar_dates[next_execution_index])
    requested_qty_int = _coerce_fixed_order_quantity(order.quantity, order_id=order.order_id)
    return _FixedShadowPendingOrder(
        order=order,
        requested_quantity=requested_qty_int,
        remaining_quantity=requested_qty_int,
        next_execution_index=next_execution_index,
        priority_trade_date=order.trade_date,
        priority_sequence=_coerce_int(order.metadata.get("order_sequence")) or 0,
        lineage_root_order_id=str(lineage_root_order_id or order.order_id),
    )


def _activate_fixed_shadow_pending_state(
    *,
    state: _FixedShadowPendingOrder,
    active_pending_orders: dict[str, _FixedShadowPendingOrder],
    lineage_root_by_order_id: dict[str, str],
    active_order_id_by_lineage_root: dict[str, str],
) -> None:
    active_pending_orders[state.order.order_id] = state
    lineage_root_by_order_id[state.order.order_id] = state.lineage_root_order_id
    active_order_id_by_lineage_root[state.lineage_root_order_id] = state.order.order_id


def _remove_fixed_shadow_active_order(
    *,
    order_id: str,
    active_pending_orders: dict[str, _FixedShadowPendingOrder],
    active_order_id_by_lineage_root: dict[str, str],
) -> _FixedShadowPendingOrder | None:
    state = active_pending_orders.pop(order_id, None)
    if state is None:
        return None
    if active_order_id_by_lineage_root.get(state.lineage_root_order_id) == order_id:
        del active_order_id_by_lineage_root[state.lineage_root_order_id]
    return state


def _resolve_fixed_shadow_stale_lineage_root(
    *,
    target_order_id: str,
    active_pending_orders: Mapping[str, _FixedShadowPendingOrder],
    lineage_root_by_order_id: Mapping[str, str],
    active_order_id_by_lineage_root: Mapping[str, str],
) -> str | None:
    lineage_root_order_id = lineage_root_by_order_id.get(target_order_id)
    if lineage_root_order_id is None:
        return None
    active_order_id = active_order_id_by_lineage_root.get(lineage_root_order_id)
    if active_order_id is None or active_order_id == target_order_id:
        return None
    if active_order_id not in active_pending_orders:
        return None
    return lineage_root_order_id


def _resolve_fixed_shadow_lineage_filled_quantity(
    *,
    order_id: str,
    lineage_root_by_order_id: Mapping[str, str],
    filled_quantity_by_order_id: Mapping[str, float],
) -> int:
    lineage_root_order_id = lineage_root_by_order_id.get(order_id, order_id)
    lineage_filled_quantity = 0.0
    for candidate_order_id, filled_quantity in filled_quantity_by_order_id.items():
        if lineage_root_by_order_id.get(candidate_order_id, candidate_order_id) == lineage_root_order_id:
            lineage_filled_quantity += float(filled_quantity)
    return int(round(lineage_filled_quantity))


def _run_v1_fixed_order_case(*, case: ShadowCase) -> dict[str, Any]:
    _ensure_repo_root_on_sys_path()
    from backtest.broker.engine import BrokerConfig, SimpleBroker

    calendar_dates = _build_shadow_calendar_dates(case)
    bar_lookup = _build_shadow_bar_lookup(case)
    calendar_index_by_date = {trade_date: index for index, trade_date in enumerate(calendar_dates)}
    broker = SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=float(case.initial_capital),
            lot_size=1,
            allow_partial_fill=True,
            cash_buffer_pct=0.0,
        ),
        cost_cfg=SimpleNamespace(
            enable=False,
            commission_rate=0.0,
            min_commission=0.0,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
            include_buy_commission=True,
            include_sell_commission=True,
        ),
    )

    orders_by_trade_date: dict[str, list[Order]] = {}
    for order in _sorted_fixed_orders(case):
        orders_by_trade_date.setdefault(order.trade_date, []).append(order)
    order_by_id = {order.order_id: order for order in _sorted_fixed_orders(case)}

    active_pending_orders: dict[str, _FixedShadowPendingOrder] = {}
    filled_quantity_by_order_id: dict[str, float] = {}
    scheduled_execution_trade_date_by_order_id: dict[str, str | None] = {}
    lineage_root_by_order_id: dict[str, str] = {}
    active_order_id_by_lineage_root: dict[str, str] = {}
    fills: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    rejections: list[dict[str, Any]] = []
    curve: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    bar_liquidity_remaining: dict[tuple[str, str], int] = {}
    previous_equity: float | None = None
    fill_sequence = 1
    event_sequence = 1
    rejection_sequence = 1

    for trade_date in calendar_dates:
        current_index = calendar_index_by_date[trade_date]
        executable_states = sorted(
            (
                state
                for state in active_pending_orders.values()
                if state.next_execution_index == current_index and state.remaining_quantity > 0
            ),
            key=_fixed_shadow_pending_sort_key,
        )

        for state in executable_states:
            order = state.order
            bar = bar_lookup.get((order.symbol, trade_date))
            if bar is None:
                raise ValueError(
                    f"Shadow fixed-order case {case.case_id!r} is missing execution bar for "
                    f"symbol={order.symbol!r} trade_date={trade_date!r}."
                )
            exec_price = _coerce_numeric(bar.get("open"))
            if exec_price is None or exec_price <= 0:
                raise ValueError(
                    f"Shadow fixed-order case {case.case_id!r} requires a positive open price for "
                    f"symbol={order.symbol!r} trade_date={trade_date!r}."
                )
            requested_quantity = float(state.remaining_quantity)
            requested_qty_int = int(state.remaining_quantity)
            bar_key = (order.symbol, trade_date)
            if bar_key not in bar_liquidity_remaining:
                initial_bar_liquidity = _resolve_fixed_order_bar_liquidity(
                    case=case,
                    bar_lookup=bar_lookup,
                    symbol=order.symbol,
                    execution_trade_date=trade_date,
                )
                if initial_bar_liquidity is not None:
                    bar_liquidity_remaining[bar_key] = initial_bar_liquidity
            remaining_bar_liquidity = bar_liquidity_remaining.get(bar_key)
            effective_qty_int = requested_qty_int
            volume_limited = False
            if remaining_bar_liquidity is not None:
                effective_qty_int = min(requested_qty_int, max(int(remaining_bar_liquidity), 0))
                volume_limited = effective_qty_int < requested_qty_int
            position_qty_before = broker.position_qty(order.symbol)

            if not _can_fixed_shadow_order_execute(order=order, exec_price=float(exec_price)):
                if _is_fixed_shadow_gtc_limit_order(order):
                    state.next_execution_index = _next_calendar_index(current_index, calendar_dates)
                    continue
                filled_quantity = 0.0
                order_status = "rejected"
                rejections.append(
                    {
                        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                        "order_id": order.order_id,
                        "stage": "execution",
                        "trade_date": order.trade_date,
                        "symbol": order.symbol,
                        "side": order.side.value,
                        "requested_quantity": requested_quantity,
                        "reason_code": "limit_not_reached",
                        "message": "Derived from repo-local fixed-order V1 bridge limit check.",
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "execution_trade_date": trade_date,
                            "filled_quantity": 0.0,
                            "unfilled_quantity": float(requested_quantity),
                            "max_volume_fraction": float(case.max_volume_fraction),
                        },
                    }
                )
                rejection_sequence += 1
                filled_quantity_by_order_id[order.order_id] = float(
                    filled_quantity_by_order_id.get(order.order_id, 0.0)
                )
                _remove_fixed_shadow_active_order(
                    order_id=order.order_id,
                    active_pending_orders=active_pending_orders,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )
                continue

            if order.side is ExecutionSide.BUY:
                broker_fill = broker.buy(
                    trade_date=trade_date,
                    stock_code=order.symbol,
                    price=exec_price,
                    qty=effective_qty_int,
                )
            elif order.side is ExecutionSide.SELL:
                broker_fill = broker.sell(
                    trade_date=trade_date,
                    stock_code=order.symbol,
                    price=exec_price,
                    qty=effective_qty_int,
                )
            else:
                raise ValueError(
                    f"Shadow fixed-order case {case.case_id!r} does not support side={order.side!r}."
                )

            filled_quantity = float(broker_fill.qty) if broker_fill is not None else 0.0
            if order.order_id not in scheduled_execution_trade_date_by_order_id:
                scheduled_execution_trade_date_by_order_id[order.order_id] = trade_date
            filled_quantity_by_order_id[order.order_id] = float(
                filled_quantity_by_order_id.get(order.order_id, 0.0) + filled_quantity
            )
            if remaining_bar_liquidity is not None:
                bar_liquidity_remaining[bar_key] = max(int(remaining_bar_liquidity) - int(round(filled_quantity)), 0)

            if broker_fill is not None and filled_quantity > 0:
                fills.append(
                    {
                        "fill_id": f"v1:fixed:{fill_sequence:04d}:fill",
                        "order_id": order.order_id,
                        "trade_date": trade_date,
                        "symbol": order.symbol,
                        "side": order.side.value,
                        "quantity": filled_quantity,
                        "price": float(broker_fill.price),
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "legacy_reason": order.reason,
                        },
                    }
                )
                fill_sequence += 1

            remaining_quantity_after = max(float(requested_quantity) - filled_quantity, 0.0)
            state.remaining_quantity = int(round(remaining_quantity_after))

            if _is_fixed_shadow_gtc_limit_order(order):
                if state.remaining_quantity > 0:
                    state.next_execution_index = _next_calendar_index(current_index, calendar_dates)
                else:
                    _remove_fixed_shadow_active_order(
                        order_id=order.order_id,
                        active_pending_orders=active_pending_orders,
                        active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                    )
            else:
                _remove_fixed_shadow_active_order(
                    order_id=order.order_id,
                    active_pending_orders=active_pending_orders,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )

            if filled_quantity < requested_quantity and order.tif is not TimeInForce.GTC:
                reason_code = (
                    "partial_fill_position_limit"
                    if order.side is ExecutionSide.SELL and position_qty_before < requested_qty_int and filled_quantity > 0
                    else "no_position"
                    if order.side is ExecutionSide.SELL and position_qty_before < requested_qty_int
                    else "partial_fill_volume_cap"
                    if volume_limited
                    else "partial_fill_cash_limit"
                    if order.side is ExecutionSide.BUY and filled_quantity > 0
                    else "insufficient_cash"
                    if order.side is ExecutionSide.BUY
                    else "partial_fill_position_limit"
                    if filled_quantity > 0
                    else "no_position"
                )
                rejections.append(
                    {
                        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                        "order_id": order.order_id,
                        "stage": "execution",
                        "trade_date": order.trade_date,
                        "symbol": order.symbol,
                        "side": order.side.value,
                        "requested_quantity": requested_quantity,
                        "reason_code": reason_code,
                        "message": "Derived from repo-local fixed-order V1 bridge execution result.",
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "execution_trade_date": trade_date,
                            "filled_quantity": filled_quantity,
                            "unfilled_quantity": float(requested_quantity - filled_quantity),
                            "max_volume_fraction": float(case.max_volume_fraction),
                        },
                    }
                )
                rejection_sequence += 1

        for order in orders_by_trade_date.get(trade_date, ()):
            if _is_fixed_shadow_modify_request(order):
                target_order_id = str(order.modify_target_order_id)
                target_lookup_status, target_order, target_state = _classify_fixed_shadow_control_target(
                    order=order,
                    target_order_id=target_order_id,
                    order_by_id=order_by_id,
                    active_pending_orders=active_pending_orders,
                )
                if target_lookup_status != "active_target":
                    if target_lookup_status == "inactive_target":
                        if _resolve_fixed_shadow_stale_lineage_root(
                            target_order_id=target_order_id,
                            active_pending_orders=active_pending_orders,
                            lineage_root_by_order_id=lineage_root_by_order_id,
                            active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                        ) is not None:
                            continue
                    reason_code = (
                        "incompatible_control_target"
                        if target_lookup_status == "incompatible_target"
                        else "invalid_control_target"
                    )
                    rejections.append(
                        _build_fixed_shadow_invalid_control_rejection(
                            rejection_sequence=rejection_sequence,
                            order=order,
                            target_order_id=target_order_id,
                            reason_code=reason_code,
                            target_lookup_status=target_lookup_status,
                            target_order=target_order,
                        )
                    )
                    rejection_sequence += 1
                    continue
                if target_state is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved modify target={target_order_id!r} "
                        "as active but no pending state was available."
                    )
                if target_order is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved modify target={target_order_id!r} "
                        "as active but no target order was available."
                    )
                filled_quantity_before_modify = _resolve_fixed_shadow_lineage_filled_quantity(
                    order_id=target_order_id,
                    lineage_root_by_order_id=lineage_root_by_order_id,
                    filled_quantity_by_order_id=filled_quantity_by_order_id,
                )
                requested_qty_int = _coerce_fixed_order_quantity(order.quantity, order_id=order.order_id)
                if requested_qty_int < filled_quantity_before_modify:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} modify request reduces quantity below already "
                        f"filled size. order_id={order.order_id!r} target={target_order_id!r}."
                    )
                target_state.requested_quantity = requested_qty_int
                target_state.remaining_quantity = max(requested_qty_int - filled_quantity_before_modify, 0)
                target_state.order = Order(
                    order_id=target_state.order.order_id,
                    trade_date=target_state.order.trade_date,
                    symbol=target_state.order.symbol,
                    side=target_state.order.side,
                    quantity=float(requested_qty_int),
                    order_type=target_state.order.order_type,
                    tif=target_state.order.tif,
                    limit_price=order.limit_price,
                    reason=target_state.order.reason,
                    metadata=dict(target_state.order.metadata),
                )
                events.append(
                    _build_fixed_shadow_event(
                        event_sequence=event_sequence,
                        order=order,
                        event_type="modify_acknowledged",
                        target_order_id=target_order_id,
                        extra_metadata={
                            "new_requested_quantity": float(requested_qty_int),
                            "new_limit_price": _coerce_numeric(order.limit_price),
                            "modify_priority_preserved": True,
                        },
                    )
                )
                event_sequence += 1
                continue

            if _is_fixed_shadow_replace_request(order):
                target_order_id = str(order.replace_target_order_id)
                target_lookup_status, target_order, target_state = _classify_fixed_shadow_control_target(
                    order=order,
                    target_order_id=target_order_id,
                    order_by_id=order_by_id,
                    active_pending_orders=active_pending_orders,
                )
                if target_lookup_status != "active_target":
                    if target_lookup_status == "inactive_target":
                        stale_lineage_root_order_id = _resolve_fixed_shadow_stale_lineage_root(
                            target_order_id=target_order_id,
                            active_pending_orders=active_pending_orders,
                            lineage_root_by_order_id=lineage_root_by_order_id,
                            active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                        )
                        if stale_lineage_root_order_id is not None:
                            lineage_root_by_order_id[order.order_id] = stale_lineage_root_order_id
                            continue
                    reason_code = (
                        "incompatible_control_target"
                        if target_lookup_status == "incompatible_target"
                        else "invalid_control_target"
                    )
                    rejections.append(
                        _build_fixed_shadow_invalid_control_rejection(
                            rejection_sequence=rejection_sequence,
                            order=order,
                            target_order_id=target_order_id,
                            reason_code=reason_code,
                            target_lookup_status=target_lookup_status,
                            target_order=target_order,
                        )
                    )
                    rejection_sequence += 1
                    continue
                if target_state is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved replace target={target_order_id!r} "
                        "as active but no pending state was available."
                    )
                if target_order is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved replace target={target_order_id!r} "
                        "as active but no target order was available."
                    )
                events.append(
                    _build_fixed_shadow_event(
                        event_sequence=event_sequence,
                        order=order,
                        event_type="replace_acknowledged",
                        target_order_id=target_order_id,
                    )
                )
                event_sequence += 1
                rejections.append(
                    {
                        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                        "order_id": target_state.order.order_id,
                        "stage": "execution",
                        "trade_date": target_state.order.trade_date,
                        "symbol": target_state.order.symbol,
                        "side": target_state.order.side.value,
                        "requested_quantity": float(target_state.requested_quantity),
                        "reason_code": "order_replaced",
                        "message": "Derived from repo-local fixed-order V1 bridge replace action.",
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "replacement_order_id": order.order_id,
                            "filled_quantity": float(
                                filled_quantity_by_order_id.get(target_state.order.order_id, 0.0)
                            ),
                            "unfilled_quantity": float(target_state.remaining_quantity),
                            "remaining_order_quantity": float(target_state.remaining_quantity),
                            "lineage_remaining_quantity": float(target_state.remaining_quantity),
                        },
                    }
                )
                rejection_sequence += 1
                _remove_fixed_shadow_active_order(
                    order_id=target_order_id,
                    active_pending_orders=active_pending_orders,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )
                _activate_fixed_shadow_pending_state(
                    state=_build_fixed_shadow_pending_state(
                        case=case,
                        order=order,
                        current_index=current_index,
                        calendar_dates=calendar_dates,
                        scheduled_execution_trade_date_by_order_id=scheduled_execution_trade_date_by_order_id,
                        lineage_root_order_id=target_state.lineage_root_order_id,
                    ),
                    active_pending_orders=active_pending_orders,
                    lineage_root_by_order_id=lineage_root_by_order_id,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )
                continue

            if _is_fixed_shadow_cancel_request(order):
                target_order_id = str(order.cancel_target_order_id)
                target_lookup_status, target_order, target_state = _classify_fixed_shadow_control_target(
                    order=order,
                    target_order_id=target_order_id,
                    order_by_id=order_by_id,
                    active_pending_orders=active_pending_orders,
                )
                if target_lookup_status != "active_target":
                    if target_lookup_status == "inactive_target":
                        if _resolve_fixed_shadow_stale_lineage_root(
                            target_order_id=target_order_id,
                            active_pending_orders=active_pending_orders,
                            lineage_root_by_order_id=lineage_root_by_order_id,
                            active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                        ) is not None:
                            continue
                    reason_code = (
                        "incompatible_control_target"
                        if target_lookup_status == "incompatible_target"
                        else "invalid_control_target"
                    )
                    rejections.append(
                        _build_fixed_shadow_invalid_control_rejection(
                            rejection_sequence=rejection_sequence,
                            order=order,
                            target_order_id=target_order_id,
                            reason_code=reason_code,
                            target_lookup_status=target_lookup_status,
                            target_order=target_order,
                        )
                    )
                    rejection_sequence += 1
                    continue
                if target_state is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved cancel target={target_order_id!r} "
                        "as active but no pending state was available."
                    )
                events.append(
                    _build_fixed_shadow_event(
                        event_sequence=event_sequence,
                        order=order,
                        event_type="cancel_acknowledged",
                        target_order_id=target_order_id,
                    )
                )
                event_sequence += 1
                rejections.append(
                    {
                        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                        "order_id": target_state.order.order_id,
                        "stage": "execution",
                        "trade_date": target_state.order.trade_date,
                        "symbol": target_state.order.symbol,
                        "side": target_state.order.side.value,
                        "requested_quantity": float(target_state.requested_quantity),
                        "reason_code": "order_cancelled",
                        "message": "Derived from repo-local fixed-order V1 bridge cancel action.",
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "cancel_order_id": order.order_id,
                            "filled_quantity": float(
                                filled_quantity_by_order_id.get(target_state.order.order_id, 0.0)
                            ),
                            "unfilled_quantity": float(target_state.remaining_quantity),
                            "remaining_order_quantity": float(target_state.remaining_quantity),
                        },
                    }
                )
                rejection_sequence += 1
                _remove_fixed_shadow_active_order(
                    order_id=target_order_id,
                    active_pending_orders=active_pending_orders,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )
                continue

            _activate_fixed_shadow_pending_state(
                state=_build_fixed_shadow_pending_state(
                    case=case,
                    order=order,
                    current_index=current_index,
                    calendar_dates=calendar_dates,
                    scheduled_execution_trade_date_by_order_id=scheduled_execution_trade_date_by_order_id,
                ),
                active_pending_orders=active_pending_orders,
                lineage_root_by_order_id=lineage_root_by_order_id,
                active_order_id_by_lineage_root=active_order_id_by_lineage_root,
            )

        close_price_map: dict[str, float] = {}
        for symbol in case.symbols:
            bar = bar_lookup.get((symbol, trade_date))
            if bar is None:
                continue
            close_price = _coerce_numeric(bar.get("close"))
            if close_price is None:
                close_price = _coerce_numeric(bar.get("open"))
            if close_price is None:
                continue
            close_price_map[symbol] = close_price

        equity = float(broker.mark_to_market(close_price_map, trade_date=trade_date))
        market_value_long = float(
            math.fsum(
                float(position.qty) * float(position.last_price)
                for position in broker.positions.values()
                if position.qty > 0 and position.last_price is not None
            )
        )
        daily_return = (
            None
            if previous_equity is None or math.isclose(previous_equity, 0.0, abs_tol=1e-12)
            else float(equity / previous_equity - 1.0)
        )
        curve.append(
            {
                "trade_date": trade_date,
                "equity": equity,
                "position": None,
                "daily_return": daily_return,
            }
        )
        ledger.append(
            {
                "trade_date": trade_date,
                "equity": equity,
                "cash": float(broker.cash),
                "market_value_long": market_value_long,
                "position": None,
            }
        )
        previous_equity = equity

    for state in sorted(active_pending_orders.values(), key=_fixed_shadow_pending_sort_key):
        if state.remaining_quantity <= 0 or state.order.tif is not TimeInForce.GTC:
            continue
        rejections.append(
            {
                "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                "order_id": state.order.order_id,
                "stage": "execution",
                "trade_date": state.order.trade_date,
                "symbol": state.order.symbol,
                "side": state.order.side.value,
                "requested_quantity": float(state.requested_quantity),
                "reason_code": "gtc_expired",
                "message": "Derived from repo-local fixed-order V1 bridge run-end cleanup.",
                "metadata": {
                    "source": "repo_local_v1_fixed_order_bridge",
                    "filled_quantity": float(filled_quantity_by_order_id.get(state.order.order_id, 0.0)),
                    "unfilled_quantity": float(state.remaining_quantity),
                    "remaining_order_quantity": float(state.remaining_quantity),
                },
            }
        )
        rejection_sequence += 1

    orders: list[dict[str, Any]] = []
    rejections = sorted(
        rejections,
        key=lambda row: (
            str(row.get("order_id") or ""),
            str(row.get("trade_date") or ""),
            str(row.get("rejection_id") or ""),
        ),
    )
    rejection_reason_codes_by_order_id: dict[str, list[str]] = {}
    for rejection in rejections:
        order_id = str(rejection.get("order_id") or "")
        if not order_id:
            continue
        rejection_reason_codes_by_order_id.setdefault(order_id, []).append(str(rejection.get("reason_code") or ""))

    for order in _sorted_fixed_orders(case):
        requested_quantity = float(order.quantity)
        filled_quantity = float(filled_quantity_by_order_id.get(order.order_id, 0.0))
        order_rejection_codes = rejection_reason_codes_by_order_id.get(order.order_id, ())
        if math.isclose(filled_quantity, requested_quantity, abs_tol=1e-12):
            order_status = "filled"
        elif filled_quantity > 0:
            order_status = "partially_filled"
        elif order_rejection_codes:
            order_status = "rejected"
        else:
            order_status = "pending"
        orders.append(
            {
                "order_id": order.order_id,
                "trade_date": order.trade_date,
                "symbol": order.symbol,
                "side": order.side.value,
                "quantity": requested_quantity,
                "requested_quantity": requested_quantity,
                "filled_quantity": filled_quantity,
                "status": order_status,
                "order_type": order.order_type.value,
                "tif": order.tif.value,
                "reason": order.reason,
                "metadata": {
                    "source": "repo_local_v1_fixed_order_bridge",
                    "execution_trade_date": scheduled_execution_trade_date_by_order_id.get(order.order_id),
                    "order_sequence": _coerce_int(order.metadata.get("order_sequence")) or 0,
                    "max_volume_fraction": float(case.max_volume_fraction),
                    "rejection_reason_codes": tuple(order_rejection_codes),
                },
            }
        )

    end_equity = float(curve[-1]["equity"]) if curve else float(case.initial_capital)
    return {
        "engine": "v1",
        "summary": {
            "total_return": _compute_total_return(end_equity=end_equity, initial_capital=case.initial_capital),
            "end_equity": end_equity,
            "max_drawdown": _compute_curve_max_drawdown(curve),
            "trade_count": int(len(fills)),
            "win_rate": None,
            "curve_point_count": int(len(curve)),
        },
        "metrics": {
            "source": "repo_local_v1_fixed_order_bridge",
            "order_count": int(len(orders)),
            "fill_count": int(len(fills)),
            "event_count": int(len(events)),
            "rejection_count": int(len(rejections)),
        },
        "trades": [],
        "curve": curve,
        "orders": orders,
        "fills": fills,
        "events": events,
        "rejections": rejections,
        "ledger": ledger,
    }


def _run_v1_broker_case(*, case: ShadowCase) -> dict[str, Any]:
    _ensure_repo_root_on_sys_path()
    from backtest.broker.runner import run_broker_portfolio

    signal_df = _build_shadow_signal_df(case)
    market_data = _build_shadow_market_data(case)
    result = run_broker_portfolio(
        signal_df,
        list(pd.DatetimeIndex(market_data.calendar.trade_dates)),
        price_frames=_build_shadow_broker_price_frames(case, signal_df=signal_df),
        logger=None,
        cfg=_build_v1_broker_cfg(case),
        spec=_build_v1_broker_spec(case),
        execution_policy=_build_v1_broker_execution_policy(),
    )
    curve_records = _serialize_v1_curve(result.merged_df)
    trade_records = _frame_to_records(result.fills_df)
    orders = _serialize_v1_broker_orders(result.orders_df)
    fills = _serialize_v1_broker_fills(result.fills_df)
    ledger = _derive_v1_broker_ledger(result.merged_df)
    end_equity = float(curve_records[-1]["equity"]) if curve_records else float(case.initial_capital)
    return {
        "engine": "v1",
        "summary": {
            "total_return": _compute_total_return(end_equity=end_equity, initial_capital=case.initial_capital),
            "end_equity": end_equity,
            "max_drawdown": _compute_curve_max_drawdown(curve_records),
            "trade_count": int(len(fills)),
            "win_rate": None,
            "curve_point_count": int(len(curve_records)),
        },
        "metrics": {
            "source": "repo_local_v1_broker_bridge",
            "order_count": int(len(orders)),
            "fill_count": int(len(fills)),
        },
        "trades": trade_records,
        "curve": curve_records,
        "orders": orders,
        "fills": fills,
        "events": [],
        "rejections": [],
        "ledger": ledger,
    }


def _build_v1_broker_cfg(case: ShadowCase) -> Any:
    return SimpleNamespace(
        run=SimpleNamespace(
            fast_pipeline=True,
            allow_missing_stock_data=False,
            topn_candidate_factor=1.0,
        ),
        paths=SimpleNamespace(
            signal_data=PROJECT_ROOT / ".tmp_shadow_signal_data",
        ),
        portfolio=SimpleNamespace(
            initial_capital=float(case.initial_capital),
            lot_size=1,
            allow_partial_fill=True,
            cash_buffer_pct=0.0,
            position_size_method="equal",
            max_positions=int(case.top_n),
            max_single_position_pct=1.0,
            max_gross_exposure=1.0,
        ),
        transaction_cost=SimpleNamespace(
            enable=False,
            commission_rate=0.0,
            min_commission=0.0,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
            include_buy_commission=True,
            include_sell_commission=True,
        ),
        trade_constraints=SimpleNamespace(
            enable_no_trade_day=False,
            enable_limit=False,
            limit_up_pct=0.098,
            limit_down_pct=0.098,
            enable_volume_limit=False,
            max_participation_rate=1.0,
            require_next_bar=False,
        ),
    )


def _build_v1_broker_spec(case: ShadowCase) -> Any:
    return SimpleNamespace(
        sort_spec=[("score", False)],
        portfolio_num_j=1,
        portfolio_num_i=int(case.top_n),
    )


def _build_v1_broker_execution_policy() -> Any:
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="next_open",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _serialize_v1_broker_orders(orders_df: pd.DataFrame) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = []
    for row in orders_df.to_dict(orient="records"):
        quantity = _coerce_numeric(row.get("qty"))
        status = str(row.get("status") or "filled").strip().lower() or "filled"
        orders.append(
            {
                "order_id": row.get("order_id"),
                "trade_date": _coerce_trade_date(row.get("trade_date")),
                "symbol": _to_jsonable(row.get("stock_code")),
                "side": _to_jsonable(row.get("side")),
                "quantity": quantity,
                "requested_quantity": quantity,
                "filled_quantity": quantity if status == "filled" else 0.0,
                "status": status,
                "order_type": "market",
                "tif": "day",
                "reason": "repo_local_v1_broker_bridge",
                "metadata": {
                    "legacy_reason": _to_jsonable(row.get("reason")),
                    "source": "repo_local_v1_broker_bridge",
                },
            }
        )
    return orders


def _serialize_v1_broker_fills(fills_df: pd.DataFrame) -> list[dict[str, Any]]:
    fills: list[dict[str, Any]] = []
    for fill_index, row in enumerate(fills_df.to_dict(orient="records"), start=1):
        fills.append(
            {
                "fill_id": f"v1:broker:{fill_index:04d}:fill",
                "order_id": row.get("order_id"),
                "trade_date": _coerce_trade_date(row.get("trade_date")),
                "symbol": _to_jsonable(row.get("stock_code")),
                "side": _to_jsonable(row.get("side")),
                "quantity": _coerce_numeric(row.get("qty")),
                "price": _coerce_numeric(row.get("price")),
                "metadata": {
                    "source": "repo_local_v1_broker_bridge",
                    "legacy_note": _to_jsonable(row.get("note")),
                },
            }
        )
    return fills


def _derive_v1_broker_ledger(merged_df: pd.DataFrame) -> list[dict[str, Any]]:
    ledger: list[dict[str, Any]] = []
    for row in merged_df.to_dict(orient="records"):
        ledger.append(
            {
                "trade_date": _coerce_trade_date(row.get("trade_date")),
                "equity": _coerce_numeric(row.get("equity")) or 0.0,
                "cash": _coerce_numeric(row.get("cash")) or 0.0,
                "market_value_long": _coerce_numeric(row.get("position_value")) or 0.0,
                "position": None,
            }
        )
    return ledger


def _compute_curve_max_drawdown(curve_records: Sequence[Mapping[str, Any]]) -> float:
    peak: float | None = None
    max_drawdown = 0.0
    for row in curve_records:
        equity = _coerce_numeric(row.get("equity"))
        if equity is None:
            continue
        peak = equity if peak is None else max(peak, equity)
        if math.isclose(float(peak), 0.0, abs_tol=1e-12):
            continue
        drawdown = float(equity / peak - 1.0)
        max_drawdown = min(max_drawdown, drawdown)
    return float(max_drawdown)


def _compute_total_return(*, end_equity: float, initial_capital: float) -> float:
    if math.isclose(float(initial_capital), 0.0, abs_tol=1e-12):
        return 0.0
    return float(float(end_equity) / float(initial_capital) - 1.0)

__all__ = ["_run_v1_case"]
