"""Shadow runner and artifact helpers for Engine V2 shadow runs."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2 import EngineRequest, run_backtest_v2
from engine_v2.adapters.gates.assessment import build_shadow_gate_assessment
from engine_v2.adapters.shadow_case_registry import (
    _build_shadow_intents,
    _build_shadow_market_data,
    _build_shadow_run_spec,
    _build_shadow_signal_adapter,
    _build_shadow_signal_df,
    _resolve_shadow_signal_input_mode,
    _sorted_fixed_orders,
    get_cached_shadow_case_registry,
    list_shadow_case_ids,
)
from engine_v2.adapters.shadow_contracts import (
    COVERAGE_AXES,
    SHADOW_CASE_SELECTORS,
    ShadowCase,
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
    _normalize_shadow_frame,
)
from engine_v2.adapters.shadow_diff import _build_shadow_diff
from engine_v2.adapters.shadow_utils import (
    PROJECT_ROOT,
    _coerce_numeric,
    _relative_manifest_path,
    _sorted_counter_dict,
    _to_jsonable,
    _write_json,
)
from engine_v2.adapters.shadow_v1_bridge import _run_v1_case
from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.domain import Order, TimeInForce
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import (
    PortfolioBuildResult,
    SignalPassthroughPortfolioPolicy,
    TopNEqualWeightPortfolioPolicy,
)


DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "out" / "v2_shadow"
ENGINE_MODES = ("v1", "v2_shadow", "v2")
_V1_RESULT_CACHE: dict[tuple[str, str], dict[str, Any]] = {}
_V2_RESULT_CACHE: dict[tuple[str, str], dict[str, Any]] = {}
_SHADOW_DIFF_CACHE: dict[tuple[str, str], dict[str, Any]] = {}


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


def run_shadow_suite(
    *,
    case_ids: Sequence[str] | None = None,
    engine_mode: str = "v2_shadow",
    output_root: str | Path | None = None,
) -> ShadowSuiteArtifacts:
    if engine_mode not in ENGINE_MODES:
        raise ValueError(f"Unsupported engine_mode={engine_mode!r}.")

    registry = get_cached_shadow_case_registry()
    selected_case_ids = (
        tuple(sorted(registry, key=str.casefold))
        if case_ids is None
        else tuple(case_ids)
    )
    unknown_case_ids = tuple(case_id for case_id in selected_case_ids if case_id not in registry)
    if unknown_case_ids:
        available = ", ".join(sorted(registry, key=str.casefold))
        unknown = ", ".join(unknown_case_ids)
        raise ValueError(f"Unknown shadow case_id={unknown!r}. Available: {available}")

    root = Path(output_root) if output_root is not None else DEFAULT_OUTPUT_ROOT
    root.mkdir(parents=True, exist_ok=True)

    runs = tuple(
        _run_shadow_case(case=registry[case_id], engine_mode=engine_mode, output_root=root)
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

    registry = get_cached_shadow_case_registry()
    if case_id not in registry:
        available = ", ".join(sorted(registry, key=str.casefold))
        raise ValueError(f"Unknown shadow case_id={case_id!r}. Available: {available}")

    case = registry[case_id]
    return _run_shadow_case(case=case, engine_mode=engine_mode, output_root=output_root)


def _run_shadow_case(
    *,
    case: ShadowCase,
    engine_mode: str,
    output_root: str | Path | None,
) -> ShadowRunArtifacts:
    root = Path(output_root) if output_root is not None else DEFAULT_OUTPUT_ROOT
    output_dir = root / case.case_id
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = _build_case_manifest(case=case, engine_mode=engine_mode, output_dir=output_dir)
    _write_json(output_dir / "case_manifest.json", manifest)

    v1_result = _get_cached_v1_result(case=case) if engine_mode in {"v1", "v2_shadow"} else None
    if v1_result is not None:
        _write_json(output_dir / "v1_result.json", v1_result)

    v2_result = _get_cached_v2_result(case=case) if engine_mode in {"v2", "v2_shadow"} else None
    if v2_result is not None:
        _write_json(output_dir / "v2_result.json", v2_result)

    shadow_diff = None
    if engine_mode == "v2_shadow":
        shadow_diff = _get_cached_shadow_diff(case=case, v1_result=v1_result, v2_result=v2_result)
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


def _get_cached_v1_result(*, case: ShadowCase) -> dict[str, Any]:
    cache_key = _shadow_case_cache_key(case)
    cached = _V1_RESULT_CACHE.get(cache_key)
    if cached is None:
        cached = _run_v1_case(case=case)
        _V1_RESULT_CACHE[cache_key] = cached
    return deepcopy(cached)


def _get_cached_v2_result(*, case: ShadowCase) -> dict[str, Any]:
    cache_key = _shadow_case_cache_key(case)
    cached = _V2_RESULT_CACHE.get(cache_key)
    if cached is None:
        cached = _run_v2_case(case=case)
        _V2_RESULT_CACHE[cache_key] = cached
    return deepcopy(cached)


def _get_cached_shadow_diff(
    *,
    case: ShadowCase,
    v1_result: Mapping[str, Any] | None,
    v2_result: Mapping[str, Any] | None,
) -> dict[str, Any]:
    cache_key = _shadow_case_cache_key(case)
    cached = _SHADOW_DIFF_CACHE.get(cache_key)
    if cached is None:
        cached = _build_shadow_diff(case=case, v1_result=v1_result, v2_result=v2_result)
        _SHADOW_DIFF_CACHE[cache_key] = cached
    return deepcopy(cached)


def _shadow_case_cache_key(case: ShadowCase) -> tuple[str, str]:
    return case.case_id, _shadow_case_cache_fingerprint(case)


def _shadow_case_cache_fingerprint(case: ShadowCase) -> str:
    normalized = _normalize_shadow_frame(case.frame)
    frame_payload = normalized.to_json(orient="split", date_format="iso", double_precision=12)
    fixed_orders_payload = [_to_jsonable(order) for order in _sorted_fixed_orders(case)]
    trade_function = case.legacy_trade_function
    payload = {
        "case_id": case.case_id,
        "comparison_type": case.comparison_type,
        "expectation": _build_case_expectation_manifest(case),
        "frame": frame_payload,
        "symbol": case.symbol,
        "top_n": int(case.top_n),
        "initial_capital": float(case.initial_capital),
        "run_spec_start_date": case.run_spec_start_date,
        "run_spec_end_date": case.run_spec_end_date,
        "portfolio_policy_mode": case.portfolio_policy_mode,
        "v1_bridge_mode": case.v1_bridge_mode,
        "fixed_orders": fixed_orders_payload,
        "legacy_trade_function": (
            f"{getattr(trade_function, '__module__', '')}.{getattr(trade_function, '__qualname__', '')}"
            if trade_function is not None
            else None
        ),
        "max_volume_fraction": float(case.max_volume_fraction),
        "sell_cash_settlement_lag": int(case.sell_cash_settlement_lag),
    }
    return json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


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


__all__ = [
    "DEFAULT_OUTPUT_ROOT",
    "ENGINE_MODES",
    "ShadowRunArtifacts",
    "ShadowSuiteArtifacts",
    "_build_shadow_diff",
    "_build_shadow_suite_manifest",
    "run_shadow_case",
    "run_shadow_suite",
]
