"""
Backtest shared context.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import TYPE_CHECKING

from core.exceptions import DataValidationError
from core.run_metadata import create_run_id

if TYPE_CHECKING:
    from backtest.artifacts import ArtifactPolicy
    from backtest.engines.contracts import ResolvedExecution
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
    from strategies.authoring.requirements import StrategyRequirements
    from strategies.descriptor import LoadedStrategyDescriptor
    from strategies.point_in_time import StrategyDataInputs
    from strategies.protocol import StrategyLike, StrategyPlan
    from strategies.spec import RiskControlSpec, StrategySpec


@dataclass(frozen=True, slots=True)
class PreparedBacktest:
    """Resolved business inputs shared by application and calculation contexts."""

    cfg: AppConfig
    spec: StrategySpec | None
    execution_policy: ExecutionPolicy
    risk_cfg: RiskControlSpec | None
    artifact_policy: ArtifactPolicy
    execution: ResolvedExecution
    start_time: str = ""
    end_time: str = ""
    stock_code_list: tuple[str, ...] | None = None
    universe_resolution: UniverseResolution | None = None
    strategy: StrategyLike | None = None
    strategy_descriptor: LoadedStrategyDescriptor | None = None
    strategy_plan: StrategyPlan | None = None
    requirements: StrategyRequirements | None = None
    strategy_data_inputs: StrategyDataInputs | None = None
    pit_snapshot: PitSnapshot | None = None

    def __post_init__(self) -> None:
        from backtest.trade_calendar import normalize_trade_date_bound

        if self.execution_policy is None:
            raise DataValidationError("prepared backtest requires an execution policy")
        start = normalize_trade_date_bound(self.start_time, name="prepared.start_time")
        end = normalize_trade_date_bound(self.end_time, name="prepared.end_time")
        if start is not None and end is not None and start > end:
            raise DataValidationError("prepared backtest requires start_time <= end_time")
        if self.stock_code_list is not None:
            object.__setattr__(self, "stock_code_list", tuple(self.stock_code_list))


@dataclass(frozen=True, slots=True)
class RunControl:
    """Only cancellation and commit admission cross the calculation boundary."""

    cancellation_check: Callable[[], None] | None = None
    completion_check: Callable[[], None] | None = None

    def __post_init__(self) -> None:
        for callback in (self.cancellation_check, self.completion_check):
            if callback is not None and not callable(callback):
                raise TypeError("run control callbacks must be callable")

    def check_cancelled(self) -> None:
        if self.cancellation_check is not None:
            self.cancellation_check()

    def begin_completion(self) -> None:
        if self.completion_check is not None:
            self.completion_check()
        else:
            self.check_cancelled()

    @classmethod
    def from_runtime_resources(cls, resources: object | None) -> RunControl:
        """Adapt an embedding caller once; calculation code uses this contract."""
        return cls(
            cancellation_check=getattr(resources, "check_cancelled", None),
            completion_check=getattr(resources, "begin_completion", None),
        )


@dataclass(frozen=True)
class BacktestContext:
    prepared: PreparedBacktest
    timing_cache: IndexTimingCache
    board_member_cache: BoardMemberCache
    board_time_cache: BoardTimeCache
    trade_state_runtime: TradeStateRuntime
    trade_calendar_cache: TradeCalendarCache
    net_value_runtime: NetValueRuntime
    execution_cache: ExecutionCache | None = None
    runtime_resources: object | None = None
    control: RunControl = field(default_factory=RunControl)
    logger: logging.Logger | None = None
    run_id: str | None = None

    @property
    def cfg(self) -> AppConfig:
        return self.prepared.cfg

    @property
    def execution(self) -> ResolvedExecution:
        return self.prepared.execution

    @property
    def spec(self) -> StrategySpec | None:
        return self.prepared.spec

    @property
    def execution_policy(self) -> ExecutionPolicy:
        return self.prepared.execution_policy

    @property
    def risk_cfg(self) -> RiskControlSpec | None:
        return self.prepared.risk_cfg

    @property
    def artifact_policy(self) -> ArtifactPolicy:
        return self.prepared.artifact_policy

    @property
    def stock_code_list(self) -> tuple[str, ...] | None:
        return self.prepared.stock_code_list

    @property
    def universe_resolution(self) -> UniverseResolution | None:
        return self.prepared.universe_resolution

    @property
    def strategy(self) -> StrategyLike | None:
        return self.prepared.strategy

    @property
    def strategy_descriptor(self) -> LoadedStrategyDescriptor | None:
        return self.prepared.strategy_descriptor

    @property
    def strategy_plan(self) -> StrategyPlan | None:
        return self.prepared.strategy_plan

    @property
    def strategy_data_inputs(self) -> StrategyDataInputs | None:
        return self.prepared.strategy_data_inputs

    @property
    def pit_snapshot(self) -> PitSnapshot | None:
        return self.prepared.pit_snapshot

    def check_cancelled(self) -> None:
        self.control.check_cancelled()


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


def prepare_backtest(
    *,
    cfg: AppConfig,
    spec: StrategySpec | None,
    execution_policy: ExecutionPolicy,
    risk_cfg: RiskControlSpec | None = None,
    artifact_policy: ArtifactPolicy | str = "none",
    start_time: str | None = None,
    end_time: str | None = None,
    stock_code_list: tuple[str, ...] | None = None,
    universe_resolution: UniverseResolution | None = None,
    strategy: StrategyLike | None = None,
    strategy_descriptor: LoadedStrategyDescriptor | None = None,
    requirements: StrategyRequirements | None = None,
    strategy_data_inputs: StrategyDataInputs | None = None,
    pit_snapshot: PitSnapshot | None = None,
) -> PreparedBacktest:
    """Resolve strategy plans before allocating mutable account/cache state."""
    from backtest.artifacts import ArtifactPolicy
    from backtest.engines.contracts import resolve_execution
    from strategies.protocol import StrategyPlan

    run_mode = str(getattr(getattr(cfg, "run", None), "run_mode", "curve") or "curve")
    execution = resolve_execution(getattr(getattr(cfg, "portfolio", None), "engine", "legacy"), run_mode)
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

    window = getattr(cfg, "backtest", None)
    return PreparedBacktest(
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        artifact_policy=ArtifactPolicy.coerce(artifact_policy),
        execution=execution,
        start_time=start_time if start_time is not None else getattr(window, "start_time", ""),
        end_time=end_time if end_time is not None else getattr(window, "end_time", ""),
        stock_code_list=stock_code_list,
        universe_resolution=universe_resolution,
        strategy=strategy,
        strategy_descriptor=strategy_descriptor,
        strategy_plan=strategy_plan,
        requirements=requirements,
        strategy_data_inputs=strategy_data_inputs,
        pit_snapshot=pit_snapshot,
    )


def create_prepared_context(
    prepared: PreparedBacktest,
    *,
    timing_cache: IndexTimingCache | None = None,
    board_member_cache: BoardMemberCache | None = None,
    board_time_cache: BoardTimeCache | None = None,
    trade_state_runtime: TradeStateRuntime | None = None,
    trade_calendar_cache: TradeCalendarCache | None = None,
    net_value_runtime: NetValueRuntime | None = None,
    execution_cache: ExecutionCache | None = None,
    runtime_resources: object | None = None,
    control: RunControl | None = None,
    logger: logging.Logger | None = None,
    run_id: str | None = None,
) -> BacktestContext:
    """Allocate one run's state without resolving or recompiling its inputs."""
    from backtest.netvalue.positions import create_net_value_runtime
    from backtest.signal.board_cache import create_board_time_cache
    from backtest.trade_state_machine import create_trade_state_runtime
    from core.market_timing import create_index_timing_cache
    from data.timing_readers import create_board_member_cache
    from data.trade_calendar import create_trade_calendar_cache

    return BacktestContext(
        prepared=prepared,
        timing_cache=timing_cache if timing_cache is not None else create_index_timing_cache(),
        board_member_cache=board_member_cache if board_member_cache is not None else create_board_member_cache(),
        board_time_cache=board_time_cache if board_time_cache is not None else create_board_time_cache(),
        trade_state_runtime=(trade_state_runtime if trade_state_runtime is not None else create_trade_state_runtime()),
        trade_calendar_cache=(
            trade_calendar_cache if trade_calendar_cache is not None else create_trade_calendar_cache()
        ),
        net_value_runtime=net_value_runtime if net_value_runtime is not None else create_net_value_runtime(),
        execution_cache=execution_cache,
        runtime_resources=runtime_resources,
        control=control if control is not None else RunControl.from_runtime_resources(runtime_resources),
        logger=logger,
        run_id=str(run_id or "").strip() or create_run_id(),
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
