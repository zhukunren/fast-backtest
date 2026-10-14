"""Explicit, data-only disclosure boundary for Web strategy authoring.

This module publishes supported business contracts, never implementation files,
loader/compiler objects, recipe paths or runtime configuration. It is not a code
execution sandbox; candidates still require an independent execution boundary.
"""

from __future__ import annotations

import json

from .public_examples import panel_example, single_example

PUBLIC_CONTRACT_VERSION = "web-strategy-authoring-v1"
_CAPABILITY_FIELDS = (
    "id",
    "title",
    "summary",
    "profiles",
    "author_hooks",
    "meta_keys",
    "required_input_columns",
    "produced_columns",
    "depends_on",
    "conflicts_with",
    "requires_any",
    "requires_full_panel",
    "prerequisites",
)
_FIELD_FIELDS = ("name", "aliases", "description", "dtype", "nullable", "role", "unit")


def public_authoring_contract(request: dict) -> dict:
    from .capabilities import capability_payload
    from .fields import field_catalog_payload

    catalog = capability_payload(
        runtime_id="v1", portfolio_engine=request.get("portfolio_engine"), run_mode=request.get("run_mode", "curve")
    )
    fields = field_catalog_payload()
    capabilities = []
    for record in sorted(catalog["capabilities"], key=lambda item: item["id"].casefold()):
        projected = {key: record[key] for key in _CAPABILITY_FIELDS if key in record}
        projected["availability"] = record.get("runtime", {}).get("status", "unavailable")
        capabilities.append(projected)
    return {
        "version": PUBLIC_CONTRACT_VERSION,
        "imports": ["numpy", "pandas", "strategies.api"],
        "isolation_support": {
            "base_panel": "verified",
            "standard_feature_graph": "verified",
            "custom_feature_graph": "verified",
            "single": "verified_fixture",
            "fixed_rebalance": "verified_fixture",
            "target_weight": "verified_fixture",
            "timing_pit_reference_inputs": "verified_fixture",
        },
        "capabilities": capabilities,
        "base_input_fields": fields["base_input_fields"],
        "fields": [
            {key: record[key] for key in _FIELD_FIELDS if key in record}
            for record in sorted(fields["fields"], key=lambda item: item["name"].casefold())
        ],
        "reserved_fields": fields["reserved_fields"],
        "panel_api": {
            "PanelView": [
                "row_count",
                "column_names",
                "column(name)",
                "series(name)",
                "stock_id_by_row",
                "date_id_by_row",
                "stock_slice(stock_id)",
                "date_rows(date_id)",
                "universe_eligible",
            ],
            "FeatureBatch": "FeatureBatch(columns={name: one_dimensional_array})",
            "SignalBatch": "SignalBatch(buy_raw=bool_array, sell_raw=bool_array, columns={name: array})",
            "frame_helpers": [
                "compute_feature_batch(panel, builder, strategy_meta=meta)",
                "compute_signal_batch(panel, builder)",
            ],
            "feature_declaration": (
                "Assign Strategy.FEATURE_GRAPH = build_shared_panel_feature_graph(Strategy, graph_id=stable_name, "
                "input_names=all_feature_inputs, output_names=ordered_feature_names, output_dtypes={name: dtype}). "
                "The declaration must match compute_features exactly. Use only public API types for other graphs."
            ),
        },
        "graph_api": {
            "SharedFeatureGraph": "graph.add(operation_id, inputs, output_name=name, params={...}); graph.freeze()",
            "SharedBaseRef": "SharedBaseRef(name)",
            "SharedFeatureRef": "SharedFeatureRef(name, node_id=owner_node, dtype='float64')",
            "ParamRef": "ParamRef(name) in graph params binds a declared strategy parameter",
            "SharedFeatureNodeSpec": "Typed node declaration with inputs, output, scope, lookback and output dtype",
            "SharedArrayBatchKernel": (
                "SharedArrayBatchKernel(kernel_id, inputs, output_names, executor); executor(values, row_space) "
                "returns an aligned mapping of arrays. Custom Python always executes in the strategy sandbox."
            ),
        },
        "timing_api": {
            "build_index_time_ok": "build_index_time_ok(strategy_meta=meta, build_index_timing_signal=formula, stock_code=code)",
            "build_board_time_ok": "build_board_time_ok(strategy_meta=meta, build_board_timing_signal=formula, board_code=code)",
            "data_access": "Timing readers expose only the current service-supplied frame; arbitrary symbols, paths and private data cannot be read from an author callback.",
        },
        "rules": [
            "Each returned array is one dimensional and position-aligned with every input row.",
            "Preserve stock_code, trade_date, row count/order and all input columns; never overwrite OHLCV.",
            "Sort by stock_code and trade_date before grouped rolling, shift or pct_change; restore input row order.",
            "Feature scope stock uses only each stock's history; cross_section may use the complete current cross-section.",
            "Features run before declared market rank/aggregate and cross-section transforms; signals consume their outputs.",
            "Only return raw buy/sell intent and finite numeric ranking columns; execution and costs belong to the service.",
            "Extra source columns must be declared in both required_fields and price_columns.",
            "Publish/availability timestamps must not be later than the observation's decision date.",
            "Parameter defaults, bounds and choices use strategy_parameter_specs and runtime_parameters.",
            "Custom target weights use allocation_method=custom and build_target_weights(context), without signal hooks.",
            "TargetWeightContext contains the current market_slice, positions, sellable_quantities, actual_weights, "
            "cash, equity, parameters and previous targets. Return absolute weights; None keeps targets; an empty dict clears them.",
            "Unsupported engine/capability combinations must be reported, never bypassed by changing the fixed request.",
        ],
        "example": single_example() if request.get("run_mode") == "single" else panel_example(request),
    }


def public_authoring_text(request: dict) -> str:
    return json.dumps(public_authoring_contract(request), ensure_ascii=False, indent=2, allow_nan=False)
