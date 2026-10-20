"""
Backtest shared context.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from types import SimpleNamespace
from typing import TYPE_CHECKING

from core.exceptions import DataValidationError
from core.run_metadata import create_run_id

if TYPE_CHECKING:
    from backtest.artifacts import ArtifactPolicy
    from backtest.netvalue.positions import NetValueRuntime
    from backtest.signal.board_cache import BoardTimeCache
    from backtest.trade_state_machine import TradeStateRuntime
    from config.models import AppConfig
    from core.caching.plan_cache import ExecutionCache
    from core.execution_policy import ExecutionPolicy
    from core.market_timing import BoardMemberCache, IndexTimingCache
    from core.universe import UniverseResolution
    from data.pit_contract import PitSnapshot
    from data.trade_calendar import TradeCalendarCache
    from strategies.descriptor import LoadedStrategyDescriptor
    from strategies.point_in_time import StrategyDataInputs
    from strategies.protocol import StrategyLike, StrategyPlan
    from strategies.spec import RiskControlSpec, StrategySpec


@dataclass(frozen=True)
class BacktestContext:
    cfg: AppConfig
    spec: StrategySpec | None
    execution_policy: ExecutionPolicy
    risk_cfg: RiskControlSpec | None
    artifact_policy: ArtifactPolicy
    timing_cache: IndexTimingCache
    board_member_cache: BoardMemberCache
    board_time_cache: BoardTimeCache
    trade_state_runtime: TradeStateRuntime
    trade_calendar_cache: TradeCalendarCache
    net_value_runtime: NetValueRuntime
    stock_code_list: tuple[str, ...] | None = None
    universe_resolution: UniverseResolution | None = None
    strategy: StrategyLike | None = None
    strategy_descriptor: LoadedStrategyDescriptor | None = None
    strategy_plan: StrategyPlan | None = None
    execution_cache: ExecutionCache | None = None
    runtime_resources: object | None = None
    strategy_data_inputs: StrategyDataInputs | None = None
    logger: logging.Logger | None = None
    run_id: str | None = None
    defer_artifact_publish: bool = False
    pit_snapshot: PitSnapshot | None = None

    def check_cancelled(self) -> None:
        """Use the caller-owned cancellation handle without importing an app host."""
        callback = getattr(self.runtime_resources, "check_cancelled", None)
        if callback is not None:
            callback()

    def begin_completion(self) -> None:
        callback = getattr(self.runtime_resources, "begin_completion", None)
        if callback is not None:
            callback()
        else:
            self.check_cancelled()


def validate_panel_context(
    ctx: BacktestContext | None, *, requires_signals: bool
) -> tuple[LoadedStrategyDescriptor, StrategyLike]:
    """Validate shared panel invariants before feature or signal execution."""
    if ctx is None:
        raise DataValidationError("panel execution requires an explicit context")
    descriptor = getattr(ctx, "strategy_descriptor", None)
    strategy = getattr(ctx, "strategy", None)
    if descriptor is None:
        raise DataValidationError("panel execution requires the loaded strategy descriptor")
    if strategy is None:
        raise DataValidationError("panel execution requires an explicit strategy")
    if getattr(descriptor, "strategy", None) is not strategy:
        raise DataValidationError("panel execution requires descriptor and context to own the same strategy")
    plan = getattr(descriptor, "plan", None)
    if plan is None:
        raise DataValidationError("panel execution requires the descriptor-owned strategy plan")
    if bool(getattr(plan, "uses_target_weights", False)) == requires_signals:
        raise DataValidationError("panel decision kind does not match the requested execution path")
    if str(getattr(plan, "execution_mode", "")).strip().casefold() != "panel":
        raise DataValidationError("panel execution requires strategy plan execution_mode='panel'")
    shared_plan = getattr(plan, "shared_plan", None)
    if shared_plan is None:
        raise DataValidationError("panel execution requires the descriptor-owned shared strategy plan")
    if str(getattr(shared_plan, "execution_mode", "")).strip().casefold() != "panel":
        raise DataValidationError("panel execution requires shared strategy plan execution_mode='panel'")
    context_plan = getattr(ctx, "strategy_plan", None)
    if context_plan is not None and context_plan is not plan:
        raise DataValidationError("panel execution requires context.strategy_plan to match descriptor.plan")
    feature_plan = getattr(shared_plan, "feature_plan", None)
    if not bool(getattr(plan, "author_hook_compatibility", False)) and (
        feature_plan is None or not callable(getattr(feature_plan, "execute", None))
    ):
        raise DataValidationError("panel execution requires a compiled shared feature plan")
    hook_names = ("compute_features", "compute_signals") if requires_signals else ("compute_features",)
    missing_hooks = [name for name in hook_names if not callable(getattr(strategy, name, None))]
    if missing_hooks:
        raise DataValidationError("unsupported panel contract; required callable hooks: " + ", ".join(missing_hooks))
    return descriptor, strategy


def create_backtest_context(
    *,
    cfg: AppConfig,
    spec: StrategySpec | None,
    execution_policy: ExecutionPolicy,
    risk_cfg: RiskControlSpec | None = None,
    artifact_policy: ArtifactPolicy | str = "none",
    timing_cache: IndexTimingCache | None = None,
    board_member_cache: BoardMemberCache | None = None,
    board_time_cache: BoardTimeCache | None = None,
    trade_state_runtime: TradeStateRuntime | None = None,
    trade_calendar_cache: TradeCalendarCache | None = None,
    net_value_runtime: NetValueRuntime | None = None,
    stock_code_list: tuple[str, ...] | None = None,
    universe_resolution: UniverseResolution | None = None,
    strategy: StrategyLike | None = None,
    strategy_descriptor: LoadedStrategyDescriptor | None = None,
    execution_cache: ExecutionCache | None = None,
    runtime_resources: object | None = None,
    strategy_data_inputs: StrategyDataInputs | None = None,
    logger: logging.Logger | None = None,
    run_id: str | None = None,
    defer_artifact_publish: bool = False,
    pit_snapshot: PitSnapshot | None = None,
) -> BacktestContext:
    from backtest.artifacts import ArtifactPolicy
    from backtest.netvalue.positions import create_net_value_runtime
    from backtest.signal.board_cache import create_board_time_cache
    from backtest.trade_state_machine import create_trade_state_runtime
    from core.market_timing import create_index_timing_cache
    from data.timing_readers import create_board_member_cache
    from data.trade_calendar import create_trade_calendar_cache
    from strategies.protocol import StrategyPlan

    run_mode = str(getattr(getattr(cfg, "run", None), "run_mode", "curve") or "curve")
    strategy_descriptor = _ensure_panel_author_hook_plan(
        strategy_descriptor, strategy=strategy, spec=spec, cfg=cfg, run_mode=run_mode
    )
    strategy_plan = getattr(strategy_descriptor, "plan", None)
    if strategy_plan is None and run_mode.strip().casefold() == "single":
        if strategy is None:
            raise DataValidationError("single run requires an explicit strategy for StrategyPlan compilation")
        descriptor_strategy = getattr(strategy_descriptor, "strategy", None)
        if descriptor_strategy is not None and descriptor_strategy is not strategy:
            raise DataValidationError("single run requires descriptor and context to own the same strategy")
        module_path = str(
            getattr(strategy_descriptor, "module_path", "")
            or getattr(getattr(cfg, "strategy", None), "module", "")
            or type(strategy).__module__
        )
        hooks = tuple(getattr(strategy_descriptor, "hooks", ()) or ())
        strategy_plan = StrategyPlan.compile(
            module_path=module_path,
            strategy=strategy,
            execution_mode="single",
            contract_hash=str(getattr(strategy_descriptor, "contract_hash", "") or ""),
            hooks=hooks,
            feature_kernel=getattr(strategy, "FEATURE_KERNEL", None),
            feature_scope=str(getattr(spec, "feature_scope", "stock") or "stock"),
            legacy_stock_parallel_safe=(
                str(getattr(spec, "feature_scope", "stock") or "stock").strip().casefold() == "stock"
            ),
            feature_graph=getattr(strategy, "FEATURE_GRAPH", None),
            signal_kernel=getattr(strategy, "SIGNAL_KERNEL", None),
        )

    return BacktestContext(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        artifact_policy=ArtifactPolicy.coerce(artifact_policy),
        timing_cache=timing_cache if timing_cache is not None else create_index_timing_cache(),
        board_member_cache=board_member_cache if board_member_cache is not None else create_board_member_cache(),
        board_time_cache=board_time_cache if board_time_cache is not None else create_board_time_cache(),
        trade_state_runtime=(trade_state_runtime if trade_state_runtime is not None else create_trade_state_runtime()),
        trade_calendar_cache=(
            trade_calendar_cache if trade_calendar_cache is not None else create_trade_calendar_cache()
        ),
        net_value_runtime=net_value_runtime if net_value_runtime is not None else create_net_value_runtime(),
        stock_code_list=stock_code_list,
        universe_resolution=universe_resolution,
        strategy=strategy,
        strategy_descriptor=strategy_descriptor,
        strategy_plan=strategy_plan,
        execution_cache=execution_cache,
        runtime_resources=runtime_resources,
        strategy_data_inputs=strategy_data_inputs,
        logger=logger,
        run_id=str(run_id or "").strip() or create_run_id(),
        defer_artifact_publish=bool(defer_artifact_publish),
        pit_snapshot=pit_snapshot,
    )


def _ensure_panel_author_hook_plan(
    descriptor: object | None, *, strategy: object | None, spec: object | None, cfg: object, run_mode: str
) -> object | None:
    """Compile the explicit compatibility plan for direct author-hook callers.

    Production descriptors are immutable and always arrive with a lowered
    shared plan.  A small number of embedded callers construct a lightweight
    ``SimpleNamespace(strategy=...)`` descriptor around an author hook.  Keep
    that compatibility surface on the same descriptor-owned plan boundary so
    the runtime validators and executors do not need a second route.
    """

    if (
        descriptor is None
        or strategy is None
        or str(run_mode).strip().casefold() not in {"panel", "curve", "assess"}
        or getattr(descriptor, "plan", None) is not None
    ):
        return descriptor
    from strategies.protocol import StrategyPlan

    module_path = str(
        getattr(descriptor, "module_path", "")
        or getattr(getattr(cfg, "strategy", None), "module", "")
        or type(strategy).__module__
    )
    feature_scope = str(getattr(spec, "feature_scope", "stock") or "stock")
    hooks = tuple(
        name
        for name in (
            "build_board_time_ok",
            "build_single_signals",
            "build_target_weights",
            "compute_features",
            "compute_signals",
            "reset_runtime_state",
        )
        if callable(getattr(strategy, name, None))
    )
    plan = StrategyPlan.compile(
        module_path=module_path,
        strategy=strategy,
        execution_mode="panel",
        contract_hash=str(getattr(descriptor, "contract_hash", "") or ""),
        hooks=hooks,
        feature_kernel=getattr(strategy, "FEATURE_KERNEL", None),
        feature_scope=feature_scope,
        legacy_stock_parallel_safe=feature_scope.strip().casefold() == "stock",
        feature_graph=getattr(strategy, "FEATURE_GRAPH", None),
        signal_kernel=getattr(strategy, "SIGNAL_KERNEL", None),
    )
    try:
        setattr(descriptor, "plan", plan)
        return descriptor
    except (AttributeError, TypeError):
        values = dict(vars(descriptor)) if hasattr(descriptor, "__dict__") else {}
        values["plan"] = plan
        values.setdefault("strategy", strategy)
        return SimpleNamespace(**values)
