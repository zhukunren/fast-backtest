"""Loading-boundary lowering from the legacy author graph to shared IR.

The legacy graph remains available to the migration-period panel executor.  A
descriptor also builds a quant-runtime plan while loading so new consumers can
inspect one typed identity.  No execution exception is allowed to select the
legacy graph; the transition is explicit in ``SharedStrategyPlan.transition``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from core.research_identity import stable_hash
from strategies.api import SharedArrayBatchKernel as ArrayBatchKernel
from strategies.api import SharedArrayPanelView as ArrayPanelView
from strategies.api import SharedBaseRef as BaseRef
from strategies.api import SharedFeatureCompiler as FeatureCompiler
from strategies.api import SharedFeatureGraph, SharedFeatureNodeSpec
from strategies.api import SharedFeatureRef as FeatureRef

from .plan_contracts import PlanOutputBoundaries, SharedStrategyPlan, _plan_callable_hash

if TYPE_CHECKING:
    from .feature_graph import FeatureGraph as LegacyFeatureGraph


_STANDARD_OPERATIONS = frozenset(
    {
        "identity",
        "add",
        "subtract",
        "multiply",
        "divide",
        "diff",
        "clip",
        "abs",
        "divide_safe",
        "add_scalar",
        "subtract_scalar",
        "subtract_from_scalar",
        "multiply_scalar",
        "divide_scalar",
        "greater_than_scalar",
        "cast_to_float",
        "ewm_mean",
        "shift",
        "lag",
        "rolling_mean",
        "mean",
        "rolling_std",
        "std",
        "rolling_max",
        "max",
        "pct_change",
        "return",
        "log",
    }
)


def _run_legacy_kernel(values: Mapping[str, Any], row_space: object, *, kernel: object) -> Mapping[str, object]:
    panel = ArrayPanelView(values, row_space)
    execute = getattr(kernel, "execute", None)
    result = execute(panel) if callable(execute) else kernel(panel)  # type: ignore[operator]
    columns = getattr(result, "columns", result)
    if not isinstance(columns, Mapping):
        raise TypeError("legacy feature kernel must return a mapping-like FeatureBatch")
    return columns


def _kernel_operation(kernel: object) -> str:
    return str(getattr(kernel, "operation", "") or "").strip().casefold()


def _standard_params(kernel: object, operation: str) -> dict[str, object]:
    params: dict[str, object] = {}
    if operation in {"shift", "lag", "pct_change", "return", "diff"}:
        params["periods"] = int(getattr(kernel, "periods", 1))
    if operation in {"rolling_mean", "rolling_std", "mean", "std", "rolling_max", "max"}:
        params["window"] = int(getattr(kernel, "window", 1))
        params["min_periods"] = int(getattr(kernel, "min_periods", 1))
    if operation in {"add", "subtract", "multiply", "divide"}:
        return params
    return params


def _market_outputs(strategy: object) -> tuple[str, ...]:
    meta = getattr(strategy, "STRATEGY_META", {})
    if not isinstance(meta, Mapping):
        return ()
    names: list[str] = []
    for raw in meta.get("cross_section_specs", ()) or ():
        if isinstance(raw, Mapping):
            names.extend(str(raw.get(key) or "").strip() for key in ("output_col", "pct_col", "count_col"))
    return tuple(name for name in names if name)


def _default_boundaries(
    *,
    strategy: object,
    execution_mode: str,
    feature_outputs: tuple[str, ...],
    graph_boundaries: Mapping[str, tuple[str, ...]] | None = None,
) -> PlanOutputBoundaries:
    explicit = getattr(strategy, "PLAN_OUTPUT_BOUNDARIES", None)
    if explicit is None:
        meta = getattr(strategy, "STRATEGY_META", {})
        if isinstance(meta, Mapping):
            explicit = meta.get("plan_output_boundaries")
    if isinstance(explicit, PlanOutputBoundaries):
        return explicit
    if isinstance(explicit, Mapping):
        return PlanOutputBoundaries.from_mapping(explicit)

    graph_outputs = dict(graph_boundaries or {})
    mode = str(execution_mode).strip().casefold()
    from .target_weights import construction_for_strategy

    dynamic = construction_for_strategy(strategy).mode == "target_weight"
    if mode == "single":
        raw_signal = ("single_signal",)
        selection: tuple[str, ...] = ()
    elif mode == "fixed_rebalance" or dynamic:
        raw_signal = ()
        selection = ("target_weights",)
    else:
        # candidate_priority is commonly emitted by a feature node and then
        # consumed by selection; it must have one owner in the shared plan.
        raw_signal = ("buy_signal_raw", "sell_signal_raw")
        selection = ("selected_rows",)
    return PlanOutputBoundaries(
        feature=graph_outputs.get("feature", feature_outputs),
        market=graph_outputs.get("market", _market_outputs(strategy)),
        raw_signal=graph_outputs.get("raw_signal", raw_signal),
        selection=graph_outputs.get("selection", selection),
    )


def _declared_fields(strategy: object, name: str) -> tuple[str, ...]:
    value = getattr(strategy, name, ())
    if isinstance(value, str):
        values = value.split(",")
    else:
        try:
            values = tuple(value)
        except TypeError:
            return ()
    return tuple(dict.fromkeys(str(item).strip() for item in values if str(item).strip()))


def _mode_contract(strategy: object, *, execution_mode: str) -> dict[str, Any]:
    """Describe a named mode while leaving stateful execution with its owner."""

    mode = str(execution_mode or "").strip().casefold()
    from .target_weights import construction_for_strategy

    construction = construction_for_strategy(strategy)
    if construction.mode == "target_weight":
        inputs = _declared_fields(strategy, "TARGET_WEIGHT_INPUT_FIELDS")
        if construction.allocation_method != "custom":
            inputs = (construction.eligibility_col,)
            if construction.allocation_method == "score_weight":
                inputs += (construction.score_col,)
            elif construction.allocation_method == "inverse_volatility":
                inputs += (construction.volatility_col,)
        return {
            "kind": "target_weight_program",
            "input_fields": list(inputs),
            "output_fields": ["target_weights"],
            "account_feedback": "actual_close",
            "portfolio_construction": construction.to_dict(),
            "source_hash": _plan_callable_hash(getattr(strategy, "build_target_weights", None)),
        }
    if mode == "single":
        return {
            "kind": "single_signal",
            "input_fields": list(_declared_fields(strategy, "SINGLE_SIGNAL_INPUT_FIELDS")),
            "output_fields": list(_declared_fields(strategy, "SINGLE_SIGNAL_OUTPUT_FIELDS")),
            "source_hash": _plan_callable_hash(getattr(strategy, "build_single_signals", None)),
        }
    if mode == "fixed_rebalance":
        contract: dict[str, Any] = {"kind": "fixed_rebalance", "input_fields": [], "output_fields": ["target_weights"]}
        target_plan = getattr(strategy, "TARGET_WEIGHT_PLAN", None)
        to_dict = getattr(target_plan, "to_dict", None)
        if callable(to_dict):
            contract["target_weight_plan"] = to_dict()
        schedule_plans = getattr(strategy, "TARGET_WEIGHT_SCHEDULE_PLANS", None)
        if isinstance(schedule_plans, Mapping):
            schedule: dict[str, Any] = {}
            for raw_date, plan in sorted(schedule_plans.items(), key=lambda item: str(item[0]).casefold()):
                plan_to_dict = getattr(plan, "to_dict", None)
                schedule[str(raw_date)] = plan_to_dict() if callable(plan_to_dict) else plan
            contract["target_weight_schedule"] = schedule
        return contract
    return {}


def _lower_legacy_graph(graph: LegacyFeatureGraph) -> tuple[object, tuple[str, ...], tuple[str, ...]]:
    shared_graph = SharedFeatureGraph()
    feature_refs: dict[str, FeatureRef] = {}
    extension_capabilities: set[str] = set()

    for legacy_node in graph.topological_nodes():
        input_refs = tuple(feature_refs.get(name, BaseRef(name)) for name in legacy_node.input_names)
        operation = _kernel_operation(legacy_node.kernel)
        is_standard = (
            len(legacy_node.output_names) == 1
            and operation in _STANDARD_OPERATIONS
            and str(getattr(legacy_node.kernel, "output_name", "")) == legacy_node.output_names[0]
        )
        batch_kernel = None
        if not is_standard:
            capability_id = f"legacy_feature_kernel:{legacy_node.node_id}"
            extension_capabilities.add(capability_id)
            batch_kernel = ArrayBatchKernel(
                kernel_id=capability_id,
                inputs=input_refs,
                output_names=legacy_node.output_names,
                executor=lambda values, row_space, kernel=legacy_node.kernel: _run_legacy_kernel(
                    values, row_space, kernel=kernel
                ),
                source_hash=str(legacy_node.implementation_hash or ""),
            )
        for output_name in legacy_node.output_names:
            node_id = f"{legacy_node.node_id}:{output_name}"
            output = FeatureRef(output_name, node_id=node_id, dtype=legacy_node.output_dtype)
            if is_standard and output_name == legacy_node.output_names[0]:
                operation_id = operation
                params = _standard_params(legacy_node.kernel, operation)
                extension = None
            else:
                capability_id = f"legacy_feature_kernel:{legacy_node.node_id}"
                operation_id = f"extension:{capability_id}"
                params = {}
                extension = batch_kernel
            shared_graph.add_node(
                SharedFeatureNodeSpec(
                    node_id=node_id,
                    operation_id=operation_id,
                    inputs=input_refs,
                    output=output,
                    params=params,
                    lookback=legacy_node.lookback,
                    warmup=legacy_node.warmup,
                    scope=legacy_node.scope,
                    output_dtype=legacy_node.output_dtype,
                    deterministic=legacy_node.deterministic,
                    pure=legacy_node.deterministic,
                    scratch_bytes_per_row=legacy_node.scratch_bytes_per_row,
                    custom_kernel=extension,
                    row_space="panel",
                    output_stage="feature",
                )
            )
            feature_refs[output_name] = output

    compiled = FeatureCompiler().compile(shared_graph)
    # Preserve the author graph's feature column order at the public boundary.
    # The compiler may use a deterministic topological order internally, but
    # legacy panel consumers observe the order emitted by the feature hook.
    return compiled, tuple(feature_refs), tuple(sorted(extension_capabilities, key=str.casefold))


def _compile_shared_graph(
    feature_graph: object | None, *, parameters: Mapping[str, Any] | None, allow_legacy: bool = False
) -> tuple[object | None, Mapping[str, tuple[str, ...]], tuple[str, ...], bool]:
    if feature_graph is None:
        return None, {}, (), False
    if isinstance(feature_graph, SharedFeatureGraph):
        compiled = FeatureCompiler().compile(feature_graph, parameters=parameters)
        staged: dict[str, list[str]] = {}
        # ``nodes`` is the declared public output order.  The compiler still
        # uses canonical dependency order internally, but output boundaries
        # must preserve the author's stage order for stable signal inputs.
        for node in feature_graph.nodes:
            if node.export:
                staged.setdefault(node.output_stage, []).append(node.output.name)
        return compiled, {stage: tuple(names) for stage, names in staged.items()}, (), False
    if allow_legacy:
        # Keep the authoring-only graph outside the resident runtime import
        # closure.  It is loaded only for the explicit migration compatibility
        # path.
        from .feature_graph import FeatureGraph as LegacyFeatureGraph

        if isinstance(feature_graph, LegacyFeatureGraph):
            compiled, outputs, extensions = _lower_legacy_graph(feature_graph)
            return compiled, {"feature": outputs}, extensions, True
    if not allow_legacy:
        raise TypeError(
            "legacy strategies.feature_graph.FeatureGraph is authoring-only; "
            "use quant_runtime.features.graph.FeatureGraph for loaded strategies"
        )
    raise TypeError(
        "strategy feature graph must be strategies.feature_graph.FeatureGraph "
        "or quant_runtime.features.graph.FeatureGraph"
    )


def lower_strategy_plan(
    *,
    module_path: str,
    strategy: object,
    execution_mode: str,
    feature_graph: object | None = None,
    parameters: Mapping[str, Any] | None = None,
    _allow_legacy: bool = False,
    compile_panel_hook: bool = False,
    source_sha256: str = "",
) -> SharedStrategyPlan:
    """Build one shared plan at the descriptor loading boundary."""

    cross_section_plan = None
    cross_section_specs = getattr(strategy, "STRATEGY_META", {}).get("cross_section_specs", ())
    if cross_section_specs:
        from .cross_section import build_cross_section_plan

        cross_section_plan = build_cross_section_plan(cross_section_specs)

    mode = str(execution_mode or "").strip().casefold()
    compiled, graph_boundaries, extensions, legacy_graph = _compile_shared_graph(
        feature_graph, parameters=parameters, allow_legacy=bool(_allow_legacy)
    )
    if mode == "panel" and feature_graph is None and compile_panel_hook:
        from .shared_feature_adapter import CompiledPanelHookPlan

        hook = getattr(strategy, "compute_features", None)
        if not callable(hook):
            raise TypeError("panel strategy must provide a callable compute_features hook")
        compiled = CompiledPanelHookPlan(owner=str(module_path), source_sha256=source_sha256, hook=hook)
    boundaries = _default_boundaries(
        strategy=strategy,
        execution_mode=mode,
        feature_outputs=graph_boundaries.get("feature", ()),
        graph_boundaries=graph_boundaries,
    )
    dependencies = getattr(compiled, "parameter_dependencies", {}) if compiled is not None else {}
    graph_hash = str(getattr(compiled, "graph_hash", "") or "")
    transition = {
        "source_owner": ("strategies.feature_graph" if legacy_graph else "strategy_hooks"),
        "target_owner": "quant_runtime.planning.FeatureCompiler",
        "lowering_owner": "strategies.plan_lowering.lower_strategy_plan",
        "exit_owner": "quant_runtime.planning",
        "boundary": "descriptor_loading",
        "fallback_allowed": False,
    }
    identity = {
        "schema_version": "shared-strategy-plan-identity-v1",
        "module_path": str(module_path),
        "source_sha256": source_sha256,
        "execution_mode": mode,
        "graph_hash": graph_hash,
        "feature_plan": compiled.to_dict() if compiled is not None else None,
        "cross_section_plan": cross_section_plan.to_dict() if cross_section_plan is not None else None,
        "output_boundaries": boundaries.to_dict(),
        "parameter_dependencies": {node_id: list(names) for node_id, names in dependencies.items()},
        "transition": transition,
        "extensions": list(extensions),
        "mode_contract": _mode_contract(strategy, execution_mode=mode),
    }
    plan_hash = stable_hash(identity)
    return SharedStrategyPlan(
        owner=str(module_path),
        source_sha256=source_sha256,
        execution_mode=mode,
        feature_plan=compiled,
        cross_section_plan=cross_section_plan,
        output_boundaries=boundaries,
        parameter_dependencies=dependencies,
        transition=transition,
        extension_capabilities=extensions,
        graph_hash=graph_hash,
        plan_hash=plan_hash,
        mode_contract=_mode_contract(strategy, execution_mode=mode),
    )


__all__ = ["lower_strategy_plan"]
