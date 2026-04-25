"""Repo-local CLI helpers for Engine V2 shadow runs."""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import asdict, dataclass, is_dataclass, replace
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2 import EngineRequest, RunSpec, run_backtest_v2
from engine_v2.adapters.gate_assessment import build_shadow_gate_assessment
from engine_v2.adapters.shadow_case_registry import (
    _build_shadow_bar_lookup,
    _build_shadow_broker_price_frames,
    _build_shadow_calendar_dates,
    _build_shadow_intents,
    _build_shadow_materialized_orders,
    _build_shadow_market_data,
    _build_shadow_price_frames,
    _build_shadow_run_spec,
    _build_shadow_signal_adapter,
    _build_shadow_signal_df,
    _fixed_order_sort_key,
    _resolve_shadow_signal_input_mode,
    _sorted_fixed_orders,
    build_shadow_case_registry,
    list_shadow_case_ids,
)
from engine_v2.adapters.shadow_contracts import (
    COVERAGE_AXES,
    DIFF_CATEGORIES,
    SHADOW_CASE_SELECTORS,
    ShadowCase,
    ShadowEvidenceExpectation,
    ShadowExpectation,
    ShadowRunArtifacts,
    ShadowSuiteArtifacts,
    _build_case_cash_runtime_contract_manifest,
    _build_case_control_runtime_contract_manifest,
    _build_case_exact_order_bridge_contract_manifest,
    _build_case_exact_order_cash_runtime_contract_manifest,
    _build_case_exact_order_execution_runtime_contract_manifest,
    _build_case_exact_order_multi_order_contract_manifest,
    _build_case_exact_order_portfolio_runtime_contract_manifest,
    _build_case_execution_runtime_contract_manifest,
    _build_case_ledger_runtime_contract_manifest,
    _build_case_portfolio_runtime_contract_manifest,
    _build_case_replace_gate_contract_manifest,
    _build_case_runtime_contract_manifest,
    _coerce_int,
    _coerce_trade_date,
    _normalize_shadow_frame,
    _resolve_shadow_case_selector,
)
from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionSide, ExecutionTiming, Frequency, Order, OrderType, TimeInForce
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import (
    PortfolioBuildResult,
    PortfolioContext,
    SignalPassthroughPortfolioPolicy,
    TopNEqualWeightPortfolioPolicy,
)
from engine_v2.strategy import LegacySignalAdapter


PROJECT_ROOT = Path(__file__).resolve().parents[3]
REPO_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "out" / "v2_shadow"
ENGINE_MODES = ("v1", "v2_shadow", "v2")


class _EmptyLegacyStrategy:
    def generate_intents(self, *, run_spec, market_data):
        del run_spec, market_data
        return ()


@dataclass(frozen=True, slots=True)
class _FixedOrdersPortfolioPolicy:
    orders: tuple[Order, ...]

    def build_orders(self, *, intents, context):
        del intents, context
        return PortfolioBuildResult(orders=self.orders)


@dataclass(slots=True)
class _FixedShadowPendingOrder:
    order: Order
    requested_quantity: int
    remaining_quantity: int
    next_execution_index: int | None
    priority_trade_date: str
    priority_sequence: int
    lineage_root_order_id: str


def run_shadow_suite(
    *,
    case_ids: Sequence[str] | None = None,
    engine_mode: str = "v2_shadow",
    output_root: str | Path | None = None,
) -> ShadowSuiteArtifacts:
    if engine_mode not in ENGINE_MODES:
        raise ValueError(f"Unsupported engine_mode={engine_mode!r}.")

    registry = build_shadow_case_registry()
    selected_case_ids = (
        tuple(sorted(registry, key=str.casefold))
        if case_ids is None
        else tuple(case_ids)
    )
    root = Path(output_root) if output_root is not None else DEFAULT_OUTPUT_ROOT
    root.mkdir(parents=True, exist_ok=True)

    runs = tuple(
        run_shadow_case(case_id=case_id, engine_mode=engine_mode, output_root=root)
        for case_id in selected_case_ids
    )
    suite_manifest = _build_shadow_suite_manifest(
        case_ids=selected_case_ids,
        engine_mode=engine_mode,
        output_root=root,
        runs=runs,
    )
    _write_json(root / "shadow_suite_manifest.json", suite_manifest)
    return ShadowSuiteArtifacts(
        case_ids=selected_case_ids,
        engine_mode=engine_mode,
        output_root=root,
        runs=runs,
        suite_manifest=suite_manifest,
    )


def run_shadow_case(
    *,
    case_id: str,
    engine_mode: str = "v2_shadow",
    output_root: str | Path | None = None,
) -> ShadowRunArtifacts:
    if engine_mode not in ENGINE_MODES:
        raise ValueError(f"Unsupported engine_mode={engine_mode!r}.")

    registry = build_shadow_case_registry()
    if case_id not in registry:
        available = ", ".join(sorted(registry, key=str.casefold))
        raise ValueError(f"Unknown shadow case_id={case_id!r}. Available: {available}")

    case = registry[case_id]
    root = Path(output_root) if output_root is not None else DEFAULT_OUTPUT_ROOT
    output_dir = root / case.case_id
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = _build_case_manifest(case=case, engine_mode=engine_mode, output_dir=output_dir)
    _write_json(output_dir / "case_manifest.json", manifest)

    v1_result = _run_v1_case(case=case) if engine_mode in {"v1", "v2_shadow"} else None
    if v1_result is not None:
        _write_json(output_dir / "v1_result.json", v1_result)

    v2_result = _run_v2_case(case=case) if engine_mode in {"v2", "v2_shadow"} else None
    if v2_result is not None:
        _write_json(output_dir / "v2_result.json", v2_result)

    shadow_diff = None
    if engine_mode == "v2_shadow":
        shadow_diff = _build_shadow_diff(case=case, v1_result=v1_result, v2_result=v2_result)
        _write_json(output_dir / "shadow_diff.json", shadow_diff)

    return ShadowRunArtifacts(
        case=case,
        engine_mode=engine_mode,
        output_dir=output_dir,
        manifest=manifest,
        v1_result=v1_result,
        v2_result=v2_result,
        shadow_diff=shadow_diff,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run repo-local Engine V2 shadow cases.")
    parser.add_argument(
        "--case",
        default="all",
        help=(
            "Shadow case id, or selector: 'all', 'cash_runtime_contract', "
            "'portfolio_runtime_contract', 'ledger_runtime_contract', 'execution_runtime_contract', "
            "'control_runtime_contract', 'runtime_contract', 'replace_gate_contract', "
            "'exact_order_cash_runtime_contract', "
            "'exact_order_portfolio_runtime_contract', 'exact_order_execution_runtime_contract', "
            "'exact_order_bridge_contract', "
            "'exact_order_multi_order_contract'."
        ),
    )
    parser.add_argument(
        "--engine",
        choices=ENGINE_MODES,
        default="v2_shadow",
        help="Run V1 only, V2 only, or V1 formal + V2 shadow.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_ROOT),
        help="Directory used to write per-case JSON artifacts.",
    )
    parser.add_argument(
        "--list-cases",
        action="store_true",
        help="List available fixed shadow case ids and exit.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    registry = build_shadow_case_registry()
    if args.list_cases:
        for case_id in sorted(registry, key=str.casefold):
            print(case_id)
        return 0

    suite = run_shadow_suite(
        case_ids=_resolve_shadow_case_selector(selector=args.case, registry=registry),
        engine_mode=args.engine,
        output_root=args.output_dir,
    )

    exit_code = 0
    for artifacts in suite.runs:
        unexpected_diffs = (
            int(artifacts.shadow_diff["unexpected_diff_count"])
            if artifacts.shadow_diff is not None
            else 0
        )
        print(
            f"[v2_shadow] case={artifacts.case.case_id} mode={artifacts.engine_mode} "
            f"output={artifacts.output_dir} unexpected_diffs={unexpected_diffs}"
        )
        if unexpected_diffs > 0:
            exit_code = 1
    return exit_code


def _build_case_manifest(*, case: ShadowCase, engine_mode: str, output_dir: Path) -> dict[str, Any]:
    normalized = _normalize_shadow_frame(case.frame)
    intents = _build_shadow_intents(case)
    effective_signal_df = _build_shadow_signal_df(case)
    dates = normalized["trade_date"]
    gtc_order_count = sum(1 for order in case.fixed_orders if order.tif is TimeInForce.GTC)
    control_request_count = sum(
        1
        for order in case.fixed_orders
        if (
            order.cancel_target_order_id is not None
            or order.replace_target_order_id is not None
            or order.modify_target_order_id is not None
        )
    )
    cancel_request_count = sum(1 for order in case.fixed_orders if order.cancel_target_order_id is not None)
    replace_request_count = sum(1 for order in case.fixed_orders if order.replace_target_order_id is not None)
    modify_request_count = sum(1 for order in case.fixed_orders if order.modify_target_order_id is not None)
    raw_signal_count = int(normalized["direction"].astype(str).str.strip().ne("").sum())
    requested_order_type_counts: Counter[str] = Counter()
    requested_time_in_force_counts: Counter[str] = Counter()
    requested_limit_price_count = 0
    requested_order_sequence_count = 0
    requested_quantity_count = 0
    for intent in intents:
        metadata = getattr(intent, "metadata", {})
        if not isinstance(metadata, Mapping):
            continue
        requested_order_type = str(metadata.get("requested_order_type") or "").strip().lower()
        if requested_order_type:
            requested_order_type_counts[requested_order_type] += 1
        requested_time_in_force = str(metadata.get("requested_time_in_force") or "").strip().lower()
        if requested_time_in_force:
            requested_time_in_force_counts[requested_time_in_force] += 1
        requested_limit_price = metadata.get("requested_limit_price")
        if requested_limit_price is not None and not pd.isna(requested_limit_price):
            requested_limit_price_count += 1
        requested_order_sequence = metadata.get("requested_order_sequence")
        if requested_order_sequence is not None and not pd.isna(requested_order_sequence):
            requested_order_sequence_count += 1
        requested_quantity = metadata.get("requested_quantity")
        if requested_quantity is not None and not pd.isna(requested_quantity):
            requested_quantity_count += 1
    return {
        "case_id": case.case_id,
        "title": case.title,
        "description": case.description,
        "comparison_type": case.comparison_type,
        "engine_mode": engine_mode,
        "output_dir": str(output_dir),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "expectation": _build_case_expectation_manifest(case),
        "coverage": _build_case_coverage_manifest(case),
        "cash_runtime_contract": _build_case_cash_runtime_contract_manifest(case),
        "portfolio_runtime_contract": _build_case_portfolio_runtime_contract_manifest(case),
        "ledger_runtime_contract": _build_case_ledger_runtime_contract_manifest(case),
        "execution_runtime_contract": _build_case_execution_runtime_contract_manifest(case),
        "control_runtime_contract": _build_case_control_runtime_contract_manifest(case),
        "runtime_contract": _build_case_runtime_contract_manifest(case),
        "replace_gate_contract": _build_case_replace_gate_contract_manifest(case),
        "exact_order_cash_runtime_contract": _build_case_exact_order_cash_runtime_contract_manifest(case),
        "exact_order_portfolio_runtime_contract": _build_case_exact_order_portfolio_runtime_contract_manifest(case),
        "exact_order_execution_runtime_contract": _build_case_exact_order_execution_runtime_contract_manifest(case),
        "exact_order_bridge_contract": _build_case_exact_order_bridge_contract_manifest(case),
        "exact_order_multi_order_contract": _build_case_exact_order_multi_order_contract_manifest(case),
        "input_summary": {
            "symbol": case.symbol,
            "symbols": list(case.symbols),
            "symbol_count": int(len(case.symbols)),
            "top_n": int(case.top_n),
            "uses_fixed_orders": bool(case.uses_fixed_orders),
            "portfolio_policy_mode": case.portfolio_policy_mode,
            "v1_bridge_mode": case.v1_bridge_mode,
            "signal_input_mode": _resolve_shadow_signal_input_mode(case),
            "fixed_order_count": int(len(case.fixed_orders)),
            "gtc_order_count": int(gtc_order_count),
            "control_request_count": int(control_request_count),
            "cancel_request_count": int(cancel_request_count),
            "replace_request_count": int(replace_request_count),
            "modify_request_count": int(modify_request_count),
            "max_volume_fraction": float(case.max_volume_fraction),
            "sell_cash_settlement_lag": int(case.sell_cash_settlement_lag),
            "row_count": int(len(normalized)),
            "raw_signal_count": int(raw_signal_count),
            "signal_count": int(len(effective_signal_df)),
            "requested_order_type_counts": {
                key: int(requested_order_type_counts[key])
                for key in sorted(requested_order_type_counts, key=str.casefold)
            },
            "requested_time_in_force_counts": {
                key: int(requested_time_in_force_counts[key])
                for key in sorted(requested_time_in_force_counts, key=str.casefold)
            },
            "requested_limit_price_count": int(requested_limit_price_count),
            "requested_order_sequence_count": int(requested_order_sequence_count),
            "requested_quantity_count": int(requested_quantity_count),
            "start_date": str(dates.min().date()),
            "end_date": str(dates.max().date()),
            "directions": tuple(str(value).strip().lower() for value in effective_signal_df["direction"].tolist()),
        },
    }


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


def _run_v2_case(*, case: ShadowCase) -> dict[str, Any]:
    result = run_backtest_v2(_build_v2_request(case=case))
    curve_records = [_to_jsonable(row) for row in result.diagnostics.get("curve", ())]
    assess = dict(result.diagnostics.get("assess", {}))
    return {
        "engine": "v2",
        "summary": {
            "total_return": _coerce_numeric(assess.get("total_return")),
            "end_equity": _coerce_numeric(assess.get("end_equity")),
            "max_drawdown": _coerce_numeric(assess.get("max_drawdown")),
            "order_count": int(len(result.orders)),
            "fill_count": int(len(result.fills)),
            "event_count": int(len(result.events)),
            "rejection_count": int(len(result.rejections)),
            "curve_point_count": int(len(curve_records)),
        },
        "assess": _to_jsonable(assess),
        "orders": [_to_jsonable(order) for order in result.orders],
        "fills": [_to_jsonable(fill) for fill in result.fills],
        "events": [_to_jsonable(event) for event in result.events],
        "rejections": [_to_jsonable(rejection) for rejection in result.rejections],
        "ledger": [_to_jsonable(snapshot) for snapshot in result.ledger],
        "curve": curve_records,
        "execution_replay": [_to_jsonable(row) for row in result.diagnostics.get("execution_replay", ())],
        "broker_report": [_to_jsonable(row) for row in result.diagnostics.get("broker_report", ())],
    }


def _build_v2_request(*, case: ShadowCase) -> EngineRequest:
    run_spec = _build_shadow_run_spec(case)
    market_data = _build_shadow_market_data(case)
    strategy = (
        _EmptyLegacyStrategy()
        if case.uses_fixed_orders
        else _build_shadow_signal_adapter(case)
    )
    portfolio_policy = (
        _FixedOrdersPortfolioPolicy(orders=_sorted_fixed_orders(case))
        if case.uses_fixed_orders
        else (
            SignalPassthroughPortfolioPolicy()
            if case.portfolio_policy_mode == "signal_passthrough"
            else TopNEqualWeightPortfolioPolicy(top_n=case.top_n, lot_size=1)
        )
    )

    return EngineRequest(
        run_spec=run_spec,
        strategy=strategy,
        market_data=market_data,
        portfolio_policy=portfolio_policy,
        execution_policy=LongOnlyNextOpenExecutionPolicy(
            lot_size=1,
            max_volume_fraction=case.max_volume_fraction,
        ),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )


def _build_shadow_diff(
    *,
    case: ShadowCase,
    v1_result: Mapping[str, Any] | None,
    v2_result: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if v1_result is None or v2_result is None:
        raise ValueError("v2_shadow diff requires both v1_result and v2_result.")

    summary_checks = [
        _compare_scalar(
            field="total_return",
            v1_value=v1_result["summary"].get("total_return"),
            v2_value=v2_result["summary"].get("total_return"),
            comparison_type=case.comparison_type,
            explanation="Compare normalized total return from the shared fixed slice.",
        ),
        _compare_scalar(
            field="end_equity",
            v1_value=v1_result["summary"].get("end_equity"),
            v2_value=v2_result["summary"].get("end_equity"),
            comparison_type=case.comparison_type,
            explanation="Compare final equity on the shared fixed slice.",
        ),
        _compare_scalar(
            field="max_drawdown",
            v1_value=v1_result["summary"].get("max_drawdown"),
            v2_value=v2_result["summary"].get("max_drawdown"),
            comparison_type=case.comparison_type,
            explanation="Compare drawdown summary from the same input window.",
        ),
    ]
    curve_section = _compare_curve_section(
        comparison_type=case.comparison_type,
        v1_curve=v1_result.get("curve", ()),
        v2_curve=v2_result.get("curve", ()),
    )
    sections = {
        "summary": {
            "category": _dominant_category(summary_checks),
            "status": _section_status(summary_checks),
            "checks": summary_checks,
        },
        "orders": _compare_record_sequence_section(
            section_name="orders",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("orders", ()),
            v2_records=v2_result.get("orders", ()),
            field_paths=(
                "side",
                "quantity",
                "order_type",
                "tif",
            ),
            explanation="Compare the minimal repo-local broker-order facts bridged from the fixed V1 slice.",
        ),
        "fills": _compare_record_sequence_section(
            section_name="fills",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("fills", ()),
            v2_records=v2_result.get("fills", ()),
            field_paths=(
                "side",
                "quantity",
                "price",
            ),
            explanation="Compare the minimal bridged fill facts from V1 against V2 execution fills.",
        ),
        "events": _compare_record_sequence_section(
            section_name="events",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("events", ()),
            v2_records=v2_result.get("events", ()),
            field_paths=(
                "event_type",
                "order_id",
                "metadata.target_order_id",
                "metadata.new_requested_quantity",
                "metadata.new_limit_price",
                "metadata.modify_priority_preserved",
            ),
            explanation="Compare the minimal control-event facts bridged from the fixed V1 slice against V2.",
        ),
        "rejections": _compare_record_sequence_section(
            section_name="rejections",
            comparison_type=case.comparison_type,
            v1_records=_sort_shadow_rejections_for_diff(v1_result.get("rejections", ())),
            v2_records=_sort_shadow_rejections_for_diff(v2_result.get("rejections", ())),
            field_paths=("reason_code",),
            explanation="Compare structured rejection counts and reason codes when the fixed slice emits them.",
        ),
        "ledger": _compare_record_sequence_section(
            section_name="ledger",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("ledger", ()),
            v2_records=v2_result.get("ledger", ()),
            field_paths=(
                "trade_date",
                "equity",
            ),
            explanation="Compare the minimal bridged daily ledger snapshots needed for fixed-case shadow diagnostics.",
        ),
        "curve": curve_section,
    }
    intentional_divergence_explanation = _build_intentional_divergence_explanation(
        case=case,
        v2_result=v2_result,
    )
    unexpected_diff_count = sum(
        1
        for section in sections.values()
        for check in section.get("checks", ())
        if check["category"] == "bug" and check["status"] == "different"
    )
    unexpected_diff_count += sum(
        1
        for check in intentional_divergence_explanation.get("checks", ())
        if check["category"] == "bug" and check["status"] == "different"
    )
    return {
        "case_id": case.case_id,
        "comparison_type": case.comparison_type,
        "unexpected_diff_count": int(unexpected_diff_count),
        "intentional_divergence_explanation": intentional_divergence_explanation or None,
        "sections": sections,
    }


def _compare_curve_section(
    *,
    comparison_type: str,
    v1_curve: Sequence[Mapping[str, Any]],
    v2_curve: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    checks.append(
        _compare_scalar(
            field="curve_length",
            v1_value=len(v1_curve),
            v2_value=len(v2_curve),
            comparison_type=comparison_type,
            explanation="Compare the number of curve points emitted for the fixed slice.",
        )
    )
    min_length = min(len(v1_curve), len(v2_curve))
    for index in range(min_length):
        checks.append(
            _compare_scalar(
                field=f"curve[{index}].trade_date",
                v1_value=v1_curve[index].get("trade_date"),
                v2_value=v2_curve[index].get("trade_date"),
                comparison_type=comparison_type,
                explanation="Compare aligned trade_date values on the equity curve.",
            )
        )
        checks.append(
            _compare_scalar(
                field=f"curve[{index}].equity",
                v1_value=v1_curve[index].get("equity"),
                v2_value=v2_curve[index].get("equity"),
                comparison_type=comparison_type,
                explanation="Compare aligned equity values on the curve.",
            )
        )
    return {
        "category": _dominant_category(checks),
        "status": _section_status(checks),
        "checks": checks,
    }


def _sort_shadow_rejections_for_diff(records: Sequence[Mapping[str, Any]]) -> tuple[Mapping[str, Any], ...]:
    return tuple(
        sorted(
            records,
            key=lambda row: (
                str(row.get("reason_code") or ""),
                str(row.get("order_id") or ""),
                str(row.get("trade_date") or ""),
                str(row.get("rejection_id") or ""),
            ),
        )
    )


def _compare_record_sequence_section(
    *,
    section_name: str,
    comparison_type: str,
    v1_records: Sequence[Mapping[str, Any]],
    v2_records: Sequence[Mapping[str, Any]],
    field_paths: Sequence[str],
    explanation: str,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    checks.append(
        _compare_scalar(
            field=f"{section_name}_length",
            v1_value=len(v1_records),
            v2_value=len(v2_records),
            comparison_type=comparison_type,
            explanation=f"{explanation} Compare record count first.",
        )
    )
    min_length = min(len(v1_records), len(v2_records))
    for index in range(min_length):
        for field_path in field_paths:
            checks.append(
                _compare_scalar(
                    field=f"{section_name}[{index}].{field_path}",
                    v1_value=_resolve_path(v1_records[index], field_path),
                    v2_value=_resolve_path(v2_records[index], field_path),
                    comparison_type=comparison_type,
                    explanation=explanation,
                )
            )
    return {
        "category": _dominant_category(checks),
        "status": _section_status(checks),
        "checks": checks,
    }


def _compare_scalar(
    *,
    field: str,
    v1_value: Any,
    v2_value: Any,
    comparison_type: str,
    explanation: str,
) -> dict[str, Any]:
    same = _values_match(v1_value, v2_value)
    category = comparison_type if same else ("bug" if comparison_type == "expected_parity" else "intentional_divergence")
    return {
        "field": field,
        "category": category,
        "status": "match" if same else "different",
        "v1": _to_jsonable(v1_value),
        "v2": _to_jsonable(v2_value),
        "explanation": explanation,
    }


def _build_case_expectation_manifest(case: ShadowCase) -> dict[str, Any] | None:
    if case.expectation is None:
        return None
    return {
        "reason_code": case.expectation.reason_code,
        "summary": case.expectation.summary,
        "evidence_checks": [_to_jsonable(check) for check in case.expectation.evidence_checks],
    }


def _build_case_coverage_manifest(case: ShadowCase) -> dict[str, str]:
    return {
        "legacy_surface": case.legacy_surface,
        "portfolio_shape": case.portfolio_shape,
        "trade_pattern": case.trade_pattern,
        "orderbook_shape": case.orderbook_shape,
        "cash_shape": case.cash_shape,
    }


def _build_shadow_suite_manifest(
    *,
    case_ids: Sequence[str],
    engine_mode: str,
    output_root: Path,
    runs: Sequence[ShadowRunArtifacts],
) -> dict[str, Any]:
    case_status_counts: Counter[str] = Counter()
    comparison_status_counts: Counter[str] = Counter()
    intentional_divergence_status_counts: Counter[str] = Counter()
    intentional_divergence_reason_counts: Counter[str] = Counter()
    bridge_gap_reason_counts: Counter[str] = Counter()
    comparison_type_counts: Counter[str] = Counter()
    unsupported_section_counts: Counter[str] = Counter()
    coverage_counts: dict[str, Counter[str]] = {axis: Counter() for axis in COVERAGE_AXES}
    cash_runtime_contract_counts: Counter[str] = Counter()
    cash_runtime_contract_focus_counts: Counter[str] = Counter()
    cash_runtime_contract_case_count = 0
    portfolio_runtime_contract_counts: Counter[str] = Counter()
    portfolio_runtime_contract_focus_counts: Counter[str] = Counter()
    portfolio_runtime_contract_case_count = 0
    ledger_runtime_contract_counts: Counter[str] = Counter()
    ledger_runtime_contract_focus_counts: Counter[str] = Counter()
    ledger_runtime_contract_case_count = 0
    execution_runtime_contract_counts: Counter[str] = Counter()
    execution_runtime_contract_focus_counts: Counter[str] = Counter()
    execution_runtime_contract_case_count = 0
    control_runtime_contract_counts: Counter[str] = Counter()
    control_runtime_contract_focus_counts: Counter[str] = Counter()
    control_runtime_contract_case_count = 0
    runtime_contract_counts: Counter[str] = Counter()
    runtime_contract_focus_counts: Counter[str] = Counter()
    runtime_contract_case_count = 0
    replace_gate_contract_counts: Counter[str] = Counter()
    replace_gate_contract_focus_counts: Counter[str] = Counter()
    replace_gate_contract_case_count = 0
    exact_order_cash_runtime_contract_counts: Counter[str] = Counter()
    exact_order_cash_runtime_contract_focus_counts: Counter[str] = Counter()
    exact_order_cash_runtime_contract_case_count = 0
    exact_order_portfolio_runtime_contract_counts: Counter[str] = Counter()
    exact_order_portfolio_runtime_contract_focus_counts: Counter[str] = Counter()
    exact_order_portfolio_runtime_contract_case_count = 0
    exact_order_execution_runtime_contract_counts: Counter[str] = Counter()
    exact_order_execution_runtime_contract_focus_counts: Counter[str] = Counter()
    exact_order_execution_runtime_contract_case_count = 0
    exact_order_bridge_contract_counts: Counter[str] = Counter()
    exact_order_bridge_contract_focus_counts: Counter[str] = Counter()
    exact_order_bridge_contract_case_count = 0
    exact_order_multi_order_contract_counts: Counter[str] = Counter()
    exact_order_multi_order_contract_focus_counts: Counter[str] = Counter()
    exact_order_multi_order_contract_case_count = 0
    unexpected_diff_total = 0
    unexpected_diff_case_count = 0
    case_rows: list[dict[str, Any]] = []

    for artifacts in runs:
        case = artifacts.case
        coverage = _build_case_coverage_manifest(case)
        cash_runtime_contract = _build_case_cash_runtime_contract_manifest(case)
        portfolio_runtime_contract = _build_case_portfolio_runtime_contract_manifest(case)
        ledger_runtime_contract = _build_case_ledger_runtime_contract_manifest(case)
        execution_runtime_contract = _build_case_execution_runtime_contract_manifest(case)
        control_runtime_contract = _build_case_control_runtime_contract_manifest(case)
        runtime_contract = _build_case_runtime_contract_manifest(case)
        replace_gate_contract = _build_case_replace_gate_contract_manifest(case)
        exact_order_cash_runtime_contract = _build_case_exact_order_cash_runtime_contract_manifest(case)
        exact_order_portfolio_runtime_contract = _build_case_exact_order_portfolio_runtime_contract_manifest(case)
        exact_order_execution_runtime_contract = _build_case_exact_order_execution_runtime_contract_manifest(case)
        exact_order_bridge_contract = _build_case_exact_order_bridge_contract_manifest(case)
        exact_order_multi_order_contract = _build_case_exact_order_multi_order_contract_manifest(case)
        case_status = _build_suite_case_status(artifacts)
        comparison_status = _build_suite_comparison_status(artifacts)
        intentional_divergence_status = _build_suite_intentional_divergence_status(artifacts)
        unsupported_reason_codes = _build_suite_unsupported_reason_codes(artifacts.shadow_diff)
        unexpected_bug_checks = _build_suite_unexpected_bug_checks(artifacts.shadow_diff)

        comparison_type_counts[case.comparison_type] += 1
        case_status_counts[case_status] += 1
        comparison_status_counts[comparison_status] += 1
        intentional_divergence_status_counts[intentional_divergence_status] += 1
        for axis in COVERAGE_AXES:
            coverage_counts[axis][coverage[axis]] += 1
        if case.expectation is not None:
            intentional_divergence_reason_counts[case.expectation.reason_code] += 1
        if cash_runtime_contract["kind"] != "not_applicable":
            cash_runtime_contract_case_count += 1
            cash_runtime_contract_counts[str(cash_runtime_contract["kind"])] += 1
            cash_runtime_contract_focus_counts[str(cash_runtime_contract["focus"])] += 1
        if portfolio_runtime_contract["kind"] != "not_applicable":
            portfolio_runtime_contract_case_count += 1
            portfolio_runtime_contract_counts[str(portfolio_runtime_contract["kind"])] += 1
            portfolio_runtime_contract_focus_counts[str(portfolio_runtime_contract["focus"])] += 1
        if ledger_runtime_contract["kind"] != "not_applicable":
            ledger_runtime_contract_case_count += 1
            ledger_runtime_contract_counts[str(ledger_runtime_contract["kind"])] += 1
            ledger_runtime_contract_focus_counts[str(ledger_runtime_contract["focus"])] += 1
        if execution_runtime_contract["kind"] != "not_applicable":
            execution_runtime_contract_case_count += 1
            execution_runtime_contract_counts[str(execution_runtime_contract["kind"])] += 1
            execution_runtime_contract_focus_counts[str(execution_runtime_contract["focus"])] += 1
        if control_runtime_contract["kind"] != "not_applicable":
            control_runtime_contract_case_count += 1
            control_runtime_contract_counts[str(control_runtime_contract["kind"])] += 1
            control_runtime_contract_focus_counts[str(control_runtime_contract["focus"])] += 1
        if runtime_contract["kind"] != "not_applicable":
            runtime_contract_case_count += 1
            runtime_contract_counts[str(runtime_contract["kind"])] += 1
            runtime_contract_focus_counts[str(runtime_contract["focus"])] += 1
        if replace_gate_contract["kind"] != "not_applicable":
            replace_gate_contract_case_count += 1
            replace_gate_contract_counts[str(replace_gate_contract["kind"])] += 1
            replace_gate_contract_focus_counts[str(replace_gate_contract["focus"])] += 1
        if exact_order_cash_runtime_contract["kind"] != "not_applicable":
            exact_order_cash_runtime_contract_case_count += 1
            exact_order_cash_runtime_contract_counts[str(exact_order_cash_runtime_contract["kind"])] += 1
            exact_order_cash_runtime_contract_focus_counts[str(exact_order_cash_runtime_contract["focus"])] += 1
        if exact_order_portfolio_runtime_contract["kind"] != "not_applicable":
            exact_order_portfolio_runtime_contract_case_count += 1
            exact_order_portfolio_runtime_contract_counts[str(exact_order_portfolio_runtime_contract["kind"])] += 1
            exact_order_portfolio_runtime_contract_focus_counts[
                str(exact_order_portfolio_runtime_contract["focus"])
            ] += 1
        if exact_order_execution_runtime_contract["kind"] != "not_applicable":
            exact_order_execution_runtime_contract_case_count += 1
            exact_order_execution_runtime_contract_counts[
                str(exact_order_execution_runtime_contract["kind"])
            ] += 1
            exact_order_execution_runtime_contract_focus_counts[
                str(exact_order_execution_runtime_contract["focus"])
            ] += 1
        if exact_order_bridge_contract["kind"] != "not_applicable":
            exact_order_bridge_contract_case_count += 1
            exact_order_bridge_contract_counts[str(exact_order_bridge_contract["kind"])] += 1
            exact_order_bridge_contract_focus_counts[str(exact_order_bridge_contract["focus"])] += 1
        if exact_order_multi_order_contract["kind"] != "not_applicable":
            exact_order_multi_order_contract_case_count += 1
            exact_order_multi_order_contract_counts[str(exact_order_multi_order_contract["kind"])] += 1
            exact_order_multi_order_contract_focus_counts[str(exact_order_multi_order_contract["focus"])] += 1

        unexpected_diff_count = (
            int(artifacts.shadow_diff["unexpected_diff_count"])
            if artifacts.shadow_diff is not None
            else 0
        )
        unexpected_diff_total += unexpected_diff_count
        if unexpected_diff_count > 0:
            unexpected_diff_case_count += 1

        unsupported_sections = []
        if artifacts.shadow_diff is not None:
            unsupported_sections = sorted(
                (
                    section_name
                    for section_name, section in artifacts.shadow_diff["sections"].items()
                    if section.get("category") == "not_yet_supported"
                ),
                key=str.casefold,
            )
            unsupported_section_counts.update(unsupported_sections)
            bridge_gap_reason_counts.update(unsupported_reason_codes.values())

        case_rows.append(
            {
                "case_id": case.case_id,
                "case_status": case_status,
                "comparison_status": comparison_status,
                "comparison_type": case.comparison_type,
                "intentional_divergence_status": intentional_divergence_status,
                "coverage": coverage,
                "cash_runtime_contract": cash_runtime_contract,
                "portfolio_runtime_contract": portfolio_runtime_contract,
                "ledger_runtime_contract": ledger_runtime_contract,
                "execution_runtime_contract": execution_runtime_contract,
                "control_runtime_contract": control_runtime_contract,
                "runtime_contract": runtime_contract,
                "replace_gate_contract": replace_gate_contract,
                "exact_order_cash_runtime_contract": exact_order_cash_runtime_contract,
                "exact_order_portfolio_runtime_contract": exact_order_portfolio_runtime_contract,
                "exact_order_execution_runtime_contract": exact_order_execution_runtime_contract,
                "exact_order_bridge_contract": exact_order_bridge_contract,
                "exact_order_multi_order_contract": exact_order_multi_order_contract,
                "unexpected_diff_count": unexpected_diff_count,
                "intentional_divergence_reason_code": (
                    case.expectation.reason_code if case.expectation is not None else None
                ),
                "unsupported_sections": unsupported_sections,
                "unsupported_reason_codes": unsupported_reason_codes,
                "unexpected_bug_checks": unexpected_bug_checks,
                "artifacts": {
                    "case_manifest": _relative_manifest_path(
                        artifacts.output_dir / "case_manifest.json",
                        root=output_root,
                    ),
                    "v1_result": (
                        _relative_manifest_path(artifacts.output_dir / "v1_result.json", root=output_root)
                        if artifacts.v1_result is not None
                        else None
                    ),
                    "v2_result": (
                        _relative_manifest_path(artifacts.output_dir / "v2_result.json", root=output_root)
                        if artifacts.v2_result is not None
                        else None
                    ),
                    "shadow_diff": (
                        _relative_manifest_path(artifacts.output_dir / "shadow_diff.json", root=output_root)
                        if artifacts.shadow_diff is not None
                        else None
                    ),
                },
            }
        )

    summary = {
        "case_count": int(len(runs)),
        "case_status_counts": _sorted_counter_dict(case_status_counts),
        "comparison_status_counts": _sorted_counter_dict(comparison_status_counts),
        "comparison_type_counts": _sorted_counter_dict(comparison_type_counts),
        "intentional_divergence_status_counts": _sorted_counter_dict(intentional_divergence_status_counts),
        "intentional_divergence_reason_counts": _sorted_counter_dict(intentional_divergence_reason_counts),
        "bridge_gap_reason_counts": _sorted_counter_dict(bridge_gap_reason_counts),
        "unexpected_diff_total": int(unexpected_diff_total),
        "unexpected_diff_case_count": int(unexpected_diff_case_count),
        "cash_runtime_contract_case_count": int(cash_runtime_contract_case_count),
        "cash_runtime_contract_counts": _sorted_counter_dict(cash_runtime_contract_counts),
        "cash_runtime_contract_focus_counts": _sorted_counter_dict(cash_runtime_contract_focus_counts),
        "portfolio_runtime_contract_case_count": int(portfolio_runtime_contract_case_count),
        "portfolio_runtime_contract_counts": _sorted_counter_dict(portfolio_runtime_contract_counts),
        "portfolio_runtime_contract_focus_counts": _sorted_counter_dict(portfolio_runtime_contract_focus_counts),
        "ledger_runtime_contract_case_count": int(ledger_runtime_contract_case_count),
        "ledger_runtime_contract_counts": _sorted_counter_dict(ledger_runtime_contract_counts),
        "ledger_runtime_contract_focus_counts": _sorted_counter_dict(ledger_runtime_contract_focus_counts),
        "execution_runtime_contract_case_count": int(execution_runtime_contract_case_count),
        "execution_runtime_contract_counts": _sorted_counter_dict(execution_runtime_contract_counts),
        "execution_runtime_contract_focus_counts": _sorted_counter_dict(
            execution_runtime_contract_focus_counts
        ),
        "control_runtime_contract_case_count": int(control_runtime_contract_case_count),
        "control_runtime_contract_counts": _sorted_counter_dict(control_runtime_contract_counts),
        "control_runtime_contract_focus_counts": _sorted_counter_dict(
            control_runtime_contract_focus_counts
        ),
        "runtime_contract_case_count": int(runtime_contract_case_count),
        "runtime_contract_counts": _sorted_counter_dict(runtime_contract_counts),
        "runtime_contract_focus_counts": _sorted_counter_dict(runtime_contract_focus_counts),
        "replace_gate_contract_case_count": int(replace_gate_contract_case_count),
        "replace_gate_contract_counts": _sorted_counter_dict(replace_gate_contract_counts),
        "replace_gate_contract_focus_counts": _sorted_counter_dict(replace_gate_contract_focus_counts),
        "exact_order_cash_runtime_contract_case_count": int(exact_order_cash_runtime_contract_case_count),
        "exact_order_cash_runtime_contract_counts": _sorted_counter_dict(exact_order_cash_runtime_contract_counts),
        "exact_order_cash_runtime_contract_focus_counts": _sorted_counter_dict(
            exact_order_cash_runtime_contract_focus_counts
        ),
        "exact_order_portfolio_runtime_contract_case_count": int(exact_order_portfolio_runtime_contract_case_count),
        "exact_order_portfolio_runtime_contract_counts": _sorted_counter_dict(
            exact_order_portfolio_runtime_contract_counts
        ),
        "exact_order_portfolio_runtime_contract_focus_counts": _sorted_counter_dict(
            exact_order_portfolio_runtime_contract_focus_counts
        ),
        "exact_order_execution_runtime_contract_case_count": int(exact_order_execution_runtime_contract_case_count),
        "exact_order_execution_runtime_contract_counts": _sorted_counter_dict(
            exact_order_execution_runtime_contract_counts
        ),
        "exact_order_execution_runtime_contract_focus_counts": _sorted_counter_dict(
            exact_order_execution_runtime_contract_focus_counts
        ),
        "exact_order_bridge_contract_case_count": int(exact_order_bridge_contract_case_count),
        "exact_order_bridge_contract_counts": _sorted_counter_dict(exact_order_bridge_contract_counts),
        "exact_order_bridge_contract_focus_counts": _sorted_counter_dict(
            exact_order_bridge_contract_focus_counts
        ),
        "exact_order_multi_order_contract_case_count": int(exact_order_multi_order_contract_case_count),
        "exact_order_multi_order_contract_counts": _sorted_counter_dict(exact_order_multi_order_contract_counts),
        "exact_order_multi_order_contract_focus_counts": _sorted_counter_dict(
            exact_order_multi_order_contract_focus_counts
        ),
        "coverage_counts": {
            axis: _sorted_counter_dict(coverage_counts[axis])
            for axis in COVERAGE_AXES
        },
        "unsupported_section_counts": _sorted_counter_dict(unsupported_section_counts),
    }
    gate_assessment = build_shadow_gate_assessment(
        engine_mode=engine_mode,
        case_ids=case_ids,
        summary=summary,
        full_suite_case_ids=list_shadow_case_ids(),
        supported_selectors=SHADOW_CASE_SELECTORS,
        engine_modes=ENGINE_MODES,
        default_output_root=DEFAULT_OUTPUT_ROOT,
    )
    return {
        "engine_mode": engine_mode,
        "output_dir": str(output_root),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "selected_case_ids": list(case_ids),
        "summary": summary,
        "gate_assessment": gate_assessment,
        "cases": case_rows,
    }


def _build_suite_case_status(artifacts: ShadowRunArtifacts) -> str:
    if artifacts.engine_mode == "v1":
        return "v1_formal_only"
    if artifacts.engine_mode == "v2":
        return "v2_only"
    if artifacts.shadow_diff is None:
        return "comparison_not_run"
    if int(artifacts.shadow_diff["unexpected_diff_count"]) > 0:
        return "unexpected_diff_detected"
    if artifacts.case.comparison_type == "expected_parity":
        return "expected_parity_verified"
    return "intentional_divergence_verified"


def _build_suite_comparison_status(artifacts: ShadowRunArtifacts) -> str:
    if artifacts.shadow_diff is None:
        return "not_run"
    if int(artifacts.shadow_diff["unexpected_diff_count"]) > 0:
        return "unexpected_diff_detected"
    return "verified"


def _build_suite_intentional_divergence_status(artifacts: ShadowRunArtifacts) -> str:
    if artifacts.case.comparison_type != "intentional_divergence":
        return "not_applicable"
    if artifacts.shadow_diff is None:
        return "not_run"
    explanation = artifacts.shadow_diff.get("intentional_divergence_explanation")
    if not isinstance(explanation, Mapping):
        return "missing"
    return str(explanation.get("status") or "missing")


def _build_suite_unsupported_reason_codes(shadow_diff: Mapping[str, Any] | None) -> dict[str, str]:
    if shadow_diff is None:
        return {}
    sections = shadow_diff.get("sections", {})
    if not isinstance(sections, Mapping):
        return {}
    reasons: dict[str, str] = {}
    for section_name, section in sections.items():
        if not isinstance(section, Mapping):
            continue
        if section.get("category") != "not_yet_supported":
            continue
        reason_code = section.get("reason_code")
        if reason_code is None:
            continue
        reasons[str(section_name)] = str(reason_code)
    return {
        key: reasons[key]
        for key in sorted(reasons, key=str.casefold)
    }


def _build_suite_unexpected_bug_checks(shadow_diff: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    if shadow_diff is None:
        return []

    bug_checks: list[dict[str, Any]] = []
    sections = shadow_diff.get("sections", {})
    if isinstance(sections, Mapping):
        for section_name in sorted(sections, key=str.casefold):
            section = sections[section_name]
            if not isinstance(section, Mapping):
                continue
            for check in section.get("checks", ()):
                if not isinstance(check, Mapping):
                    continue
                if check.get("category") != "bug" or check.get("status") != "different":
                    continue
                bug_checks.append(
                    {
                        "source": f"sections.{section_name}",
                        "field": _to_jsonable(check.get("field")),
                    }
                )

    explanation = shadow_diff.get("intentional_divergence_explanation")
    if isinstance(explanation, Mapping):
        for check in explanation.get("checks", ()):
            if not isinstance(check, Mapping):
                continue
            if check.get("category") != "bug" or check.get("status") != "different":
                continue
            bug_checks.append(
                {
                    "source": "intentional_divergence_explanation",
                    "path": _to_jsonable(check.get("path")),
                }
            )
    return bug_checks


def _build_intentional_divergence_explanation(
    *,
    case: ShadowCase,
    v2_result: Mapping[str, Any],
) -> dict[str, Any]:
    if case.expectation is None:
        return {}
    checks = [
        _evaluate_evidence_check(v2_result=v2_result, check=check)
        for check in case.expectation.evidence_checks
    ]
    return {
        "reason_code": case.expectation.reason_code,
        "summary": case.expectation.summary,
        "status": "verified" if all(check["status"] == "match" for check in checks) else "failed",
        "checks": checks,
    }


def _evaluate_evidence_check(
    *,
    v2_result: Mapping[str, Any],
    check: ShadowEvidenceExpectation,
) -> dict[str, Any]:
    actual = _resolve_path(v2_result, check.path)
    same = _evidence_matches(actual=actual, expected=check.expected, comparison=check.comparison)
    category = "intentional_divergence" if same else "bug"
    return {
        "path": check.path,
        "comparison": check.comparison,
        "expected": _to_jsonable(check.expected),
        "actual": _to_jsonable(actual) if actual is not _MISSING else "<missing>",
        "status": "match" if same else "different",
        "category": category,
        "explanation": check.explanation,
    }


def _unsupported_section(
    *,
    explanation: str,
    reason_code: str,
    required_v1_payload: Sequence[str],
    available_v2_paths: Sequence[str],
    next_enablement: str,
) -> dict[str, Any]:
    return {
        "category": "not_yet_supported",
        "status": "unsupported",
        "checks": (),
        "reason_code": reason_code,
        "explanation": explanation,
        "bridge_gap": {
            "missing_from": "v1_result",
            "v1_current_payload": ("metrics", "trades", "curve"),
            "required_v1_payload": tuple(required_v1_payload),
            "available_v2_paths": tuple(available_v2_paths),
            "next_enablement": next_enablement,
        },
    }


def _dominant_category(checks: Sequence[Mapping[str, Any]]) -> str:
    for preferred in ("bug", "intentional_divergence", "expected_parity"):
        if any(check.get("category") == preferred for check in checks):
            return preferred
    return "expected_parity"


def _section_status(checks: Sequence[Mapping[str, Any]]) -> str:
    return "different" if any(check.get("status") == "different" for check in checks) else "match"


_MISSING = object()


def _resolve_path(root: Mapping[str, Any] | Sequence[Any] | Any, path: str) -> Any:
    current: Any = root
    for segment in path.split("."):
        if not segment:
            return _MISSING
        name = ""
        index_tokens: list[int] = []
        cursor = 0
        while cursor < len(segment):
            char = segment[cursor]
            if char == "[":
                closing = segment.find("]", cursor)
                if closing == -1:
                    return _MISSING
                token = segment[cursor + 1 : closing]
                if not token.isdigit():
                    return _MISSING
                index_tokens.append(int(token))
                cursor = closing + 1
                continue
            name += char
            cursor += 1
        if name:
            if not isinstance(current, Mapping) or name not in current:
                return _MISSING
            current = current[name]
        for index in index_tokens:
            if not isinstance(current, Sequence) or isinstance(current, (str, bytes)):
                return _MISSING
            if index >= len(current):
                return _MISSING
            current = current[index]
    return current


def _evidence_matches(*, actual: Any, expected: Any, comparison: str) -> bool:
    if actual is _MISSING:
        return False
    if comparison == "equals":
        return _values_match(actual, expected)
    if comparison == "at_least":
        try:
            return float(actual) >= float(expected)
        except (TypeError, ValueError):
            return False
    return False


def _values_match(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        if any(math.isnan(float(value)) for value in (left, right)):
            return math.isnan(float(left)) and math.isnan(float(right))
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-9)
    return left == right


def _serialize_v1_curve(equity_curve: pd.DataFrame) -> list[dict[str, Any]]:
    if equity_curve.empty:
        return []
    normalized = equity_curve.copy()
    if "trade_date" in normalized.columns:
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
    elif isinstance(normalized.index, pd.DatetimeIndex):
        normalized = normalized.reset_index(names="trade_date")
    else:
        raise ValueError("V1 equity curve must expose trade_date or DatetimeIndex.")
    records = []
    for row in normalized.to_dict(orient="records"):
        records.append(
            {
                "trade_date": _to_jsonable(row.get("trade_date")),
                "equity": _coerce_numeric(row.get("equity")),
                "position": _coerce_numeric(row.get("position")),
                "daily_return": _coerce_numeric(row.get("daily_return")),
            }
        )
    return records


def _frame_to_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    if frame.empty:
        return []
    return [_to_jsonable(record) for record in frame.to_dict(orient="records")]


def _ensure_repo_root_on_sys_path() -> None:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))


def _sorted_counter_dict(counter: Mapping[str, int]) -> dict[str, int]:
    return {
        key: int(counter[key])
        for key in sorted(counter, key=str.casefold)
    }


def _relative_manifest_path(path: Path, *, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(_to_jsonable(payload), ensure_ascii=True, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _coerce_numeric(value: Any) -> float | None:
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(numeric) or math.isinf(numeric):
        return None
    return float(numeric)


def _to_jsonable(value: Any) -> Any:
    if value is _MISSING:
        return "<missing>"
    if value is None:
        return None
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (datetime, date, pd.Timestamp)):
        timestamp = pd.Timestamp(value)
        if pd.isna(timestamp):
            return None
        return timestamp.strftime("%Y-%m-%d")
    if is_dataclass(value):
        return _to_jsonable(asdict(value))
    if isinstance(value, pd.DataFrame):
        return [_to_jsonable(item) for item in value.to_dict(orient="records")]
    if isinstance(value, pd.Series):
        return _to_jsonable(value.to_dict())
    if isinstance(value, Mapping):
        return {str(key): _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_jsonable(item) for item in value]
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return float(value)
    return value


__all__ = [
    "DEFAULT_OUTPUT_ROOT",
    "DIFF_CATEGORIES",
    "ENGINE_MODES",
    "ShadowCase",
    "ShadowEvidenceExpectation",
    "ShadowExpectation",
    "ShadowRunArtifacts",
    "ShadowSuiteArtifacts",
    "build_shadow_case_registry",
    "list_shadow_case_ids",
    "main",
    "run_shadow_case",
    "run_shadow_suite",
]


if __name__ == "__main__":
    raise SystemExit(main())
