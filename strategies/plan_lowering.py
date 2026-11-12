"""Compile strategy hooks or the shared feature graph at the loading boundary."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from core.research_identity import stable_hash
from strategies.api import SharedFeatureCompiler as FeatureCompiler
from strategies.api import SharedFeatureGraph

from .plan_contracts import PlanOutputBoundaries, SharedStrategyPlan, _plan_callable_hash


class StrategyCompilationContext:
    """Bounded immutable lowering templates for one frozen source owner.

    Only ordinary panel hooks are eligible. Every candidate retains its own
    hooks, parameter resolution, requirements, contract and StrategyPlan.
    No arrays, decisions or account state are retained.
    """

    def __init__(self, max_templates: int = 64):
        if type(max_templates) is not int or max_templates < 1:
            raise ValueError("max_templates must be positive")
        self.max_templates = max_templates
        self.templates = OrderedDict()
        self.hits = self.misses = 0

    def lower(
        self, *, module_path, strategy, execution_mode, feature_graph, parameters, compile_panel_hook, source_sha256
    ):
        from .cross_section import _KERNEL_SOURCE
        from .cross_section_contract import parse_cross_section_specs
        from .shared_feature_adapter import CompiledPanelHookPlan

        raw = getattr(strategy, "STRATEGY_META", {})
        construction = raw.get("portfolio_construction", {}) if isinstance(raw, Mapping) else None
        eligible = (
            execution_mode == "panel"
            and feature_graph is None
            and compile_panel_hook
            and source_sha256
            and isinstance(construction, Mapping)
            and construction.get("mode", "top_n") == "top_n"
        )
        arguments = dict(
            module_path=module_path,
            strategy=strategy,
            execution_mode=execution_mode,
            feature_graph=feature_graph,
            parameters=parameters,
            compile_panel_hook=compile_panel_hook,
            source_sha256=source_sha256,
        )
        if not eligible:
            return lower_strategy_plan(**arguments)
        hook = getattr(strategy, "compute_features", None)
        if not callable(hook):
            raise TypeError("panel strategy must provide a callable compute_features hook")
        boundaries = _default_boundaries(strategy=strategy, execution_mode=execution_mode, feature_outputs=())
        specs = parse_cross_section_specs(raw.get("cross_section_specs", ()))
        key = (str(module_path), source_sha256, _KERNEL_SOURCE, specs, boundaries)
        cached = self.templates.get(key)
        if cached is not None:
            self.hits += 1
            self.templates.move_to_end(key)
            return replace(
                cached,
                feature_plan=CompiledPanelHookPlan(owner=str(module_path), source_sha256=source_sha256, hook=hook),
            )
        self.misses += 1
        compiled = lower_strategy_plan(**arguments)
        # Do not retain a bound candidate instance in the reusable template.
        unbound = CompiledPanelHookPlan(owner=str(module_path), source_sha256=source_sha256, hook=_unbound_feature_hook)
        self.templates[key] = replace(compiled, feature_plan=unbound)
        if len(self.templates) > self.max_templates:
            self.templates.popitem(last=False)
        return compiled


def _unbound_feature_hook(panel):
    raise RuntimeError("a compilation template must be rebound before execution")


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


def _compile_shared_graph(
    feature_graph: object | None, *, parameters: Mapping[str, Any] | None
) -> tuple[object | None, Mapping[str, tuple[str, ...]]]:
    if feature_graph is None:
        return None, {}
    if not isinstance(feature_graph, SharedFeatureGraph):
        raise TypeError("strategy FEATURE_GRAPH must be SharedFeatureGraph")
    compiled = FeatureCompiler().compile(feature_graph, parameters=parameters)
    staged: dict[str, list[str]] = {}
    for node in feature_graph.nodes:
        if node.export:
            staged.setdefault(node.output_stage, []).append(node.output.name)
    return compiled, {stage: tuple(names) for stage, names in staged.items()}


def lower_strategy_plan(
    *,
    module_path: str,
    strategy: object,
    execution_mode: str,
    feature_graph: object | None = None,
    parameters: Mapping[str, Any] | None = None,
    compile_panel_hook: bool = True,
    source_sha256: str = "",
    compilation_context: StrategyCompilationContext | None = None,
) -> SharedStrategyPlan:
    """Build one shared plan at the descriptor loading boundary."""

    if compilation_context is not None:
        return compilation_context.lower(
            module_path=module_path,
            strategy=strategy,
            execution_mode=execution_mode,
            feature_graph=feature_graph,
            parameters=parameters,
            compile_panel_hook=compile_panel_hook,
            source_sha256=source_sha256,
        )

    cross_section_plan = None
    cross_section_specs = getattr(strategy, "STRATEGY_META", {}).get("cross_section_specs", ())
    if cross_section_specs:
        from .cross_section import build_cross_section_plan

        cross_section_plan = build_cross_section_plan(cross_section_specs)

    mode = str(execution_mode or "").strip().casefold()
    compiled, graph_boundaries = _compile_shared_graph(feature_graph, parameters=parameters)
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
        "source_owner": "shared_feature_graph" if feature_graph is not None else "strategy_hooks",
        "target_owner": "quant_runtime.planning.FeatureCompiler",
        "lowering_owner": "strategies.plan_lowering.lower_strategy_plan",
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
        graph_hash=graph_hash,
        plan_hash=plan_hash,
        mode_contract=_mode_contract(strategy, execution_mode=mode),
    )


__all__ = ["StrategyCompilationContext", "lower_strategy_plan"]
