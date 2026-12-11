"""
Backtest shared context.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from core.exceptions import DataValidationError
from core.runtime.metadata import create_run_id

if TYPE_CHECKING:
    from backtest.artifacts import ArtifactPolicy
    from backtest.engines.contracts import ResolvedExecution
    from backtest.netvalue.positions import NetValueRuntime
    from backtest.pipeline_result import BatchBacktestResult
    from backtest.signal.board_cache import BoardTimeCache
    from backtest.trade_state_machine import TradeStateRuntime
    from config.models import AppConfig
    from core.caching.plan_cache import ExecutionCache
    from core.contracts.execution import ExecutionPolicy
    from core.market.timing import BoardMemberCache, IndexTimingCache
    from core.universe import UniverseResolution
    from data.batch_panel_inputs import BatchPanelInputs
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
    require_buy_eligibility: bool = field(init=False)

    def __post_init__(self) -> None:
        from backtest.trade_calendar import normalize_trade_date_bound
        from core.contracts.config_validation import (
            after_hours_stock_code_errors,
            panel_price_adjustment_errors,
            portfolio_operation_errors,
        )

        if self.execution_policy is None:
            raise DataValidationError("prepared backtest requires an execution policy")
        adjustment_errors = panel_price_adjustment_errors(
            self.cfg, account_model=self.execution.calculation.account_model
        )
        adjustment_errors.extend(
            portfolio_operation_errors(
                self.cfg, supports_reentry_rebalance=self.execution.profile.supports_reentry_rebalance
            )
        )
        if adjustment_errors:
            raise DataValidationError("; ".join(adjustment_errors))
        if getattr(getattr(self.cfg, "portfolio", None), "account_corporate_actions", False):
            if (
                self.execution.engine_id not in {"broker", "slot_broker", "target_weight", "fixed_rebalance"}
                or self.execution.data_scope == "single_stock"
            ):
                raise DataValidationError("corporate action accounting requires a supported portfolio share ledger")
            if self.pit_snapshot is None:
                from data.pit_snapshot import configured_pit_snapshot

                object.__setattr__(self, "pit_snapshot", configured_pit_snapshot(self.cfg))
            if self.pit_snapshot is None:
                raise DataValidationError("corporate action accounting requires a verified PIT snapshot")
            if not self.pit_snapshot.verified:
                raise DataValidationError("corporate action accounting requires content-verified PIT datasets")
            self.pit_snapshot.dataset_entry("corporate_actions")
        start = normalize_trade_date_bound(self.start_time, name="prepared.start_time")
        end = normalize_trade_date_bound(self.end_time, name="prepared.end_time")
        if start is not None and end is not None and start > end:
            raise DataValidationError("prepared backtest requires start_time <= end_time")
        if self.stock_code_list is not None:
            object.__setattr__(self, "stock_code_list", tuple(self.stock_code_list))
        if self.execution.decision_kind == "signal":
            codes: tuple[str, ...]
            if self.execution.data_scope == "single_stock":
                code = str(getattr(getattr(self.cfg, "backtest", None), "default_stock_code", "") or "")
                codes = (code,) if code else ()
            elif self.stock_code_list is not None:
                codes = self.stock_code_list
            else:
                codes = self.universe_resolution.stock_code_list if self.universe_resolution is not None else ()
            timing_errors = after_hours_stock_code_errors(self.cfg, self.execution_policy, codes) if codes else []
            if timing_errors:
                raise DataValidationError(timing_errors[0])
        historical_st = bool(getattr(getattr(self.cfg, "backtest", None), "exclude_st", False))
        object.__setattr__(
            self,
            "require_buy_eligibility",
            self.execution.data_scope == "universe"
            and self.execution.decision_source == "strategy"
            and (historical_st or self.pit_snapshot is not None),
        )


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
    market_inputs: BatchPanelInputs | None = None
    control: RunControl = field(default_factory=RunControl)
    logger: logging.Logger | None = None
    run_id: str | None = None
    panel_signal_check: Callable[[BatchBacktestResult], None] | None = None
    profile_stock_coverage: dict[str, object] = field(default_factory=dict, compare=False, repr=False)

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
    if getattr(plan, "feature_kernel", None) is None and (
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
    execution: ResolvedExecution | None = None,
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

    run_mode = str(getattr(getattr(cfg, "run", None), "run_mode", "curve") or "curve")
    if execution is None:
        execution = resolve_execution(getattr(getattr(cfg, "portfolio", None), "engine", "legacy"), run_mode)
    strategy_plan = getattr(strategy_descriptor, "plan", None)
    if strategy is not None and strategy_plan is None:
        raise DataValidationError("backtest preparation requires a loaded descriptor-owned strategy plan")
    if strategy_descriptor is not None and getattr(strategy_descriptor, "strategy", None) is not strategy:
        raise DataValidationError("backtest preparation requires descriptor and context to own the same strategy")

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
    market_inputs: BatchPanelInputs | None = None,
    control: RunControl | None = None,
    logger: logging.Logger | None = None,
    run_id: str | None = None,
    panel_signal_check: Callable[[BatchBacktestResult], None] | None = None,
) -> BacktestContext:
    """Allocate one run's state without resolving or recompiling its inputs."""
    from backtest.netvalue.positions import create_net_value_runtime
    from backtest.signal.board_cache import create_board_time_cache
    from backtest.trade_state_machine import create_trade_state_runtime
    from core.market.timing import create_index_timing_cache
    from data.timing_readers import create_board_member_cache
    from data.trade_calendar import create_trade_calendar_cache

    if board_member_cache is None:
        require_board_member = bool(getattr(prepared.spec, "require_board_member", False))
        board_member_cache = create_board_member_cache(member_dict=None if require_board_member else {})

    return BacktestContext(
        prepared=prepared,
        timing_cache=timing_cache if timing_cache is not None else create_index_timing_cache(),
        board_member_cache=board_member_cache,
        board_time_cache=board_time_cache if board_time_cache is not None else create_board_time_cache(),
        trade_state_runtime=(trade_state_runtime if trade_state_runtime is not None else create_trade_state_runtime()),
        trade_calendar_cache=(
            trade_calendar_cache if trade_calendar_cache is not None else create_trade_calendar_cache()
        ),
        net_value_runtime=net_value_runtime if net_value_runtime is not None else create_net_value_runtime(),
        execution_cache=execution_cache,
        runtime_resources=runtime_resources,
        market_inputs=market_inputs,
        control=control if control is not None else RunControl.from_runtime_resources(runtime_resources),
        logger=logger,
        run_id=str(run_id or "").strip() or create_run_id(),
        panel_signal_check=panel_signal_check,
    )
