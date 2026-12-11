from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from backtest.artifacts import ArtifactPolicy
from backtest.context import PreparedBacktest, RunControl, prepare_backtest
from backtest.engines.registry import EngineCatalog, default_engine_catalog
from config import AppConfig
from core.contracts.execution import ExecutionPolicy
from core.runtime.events import JsonlRunEventLogger
from core.universe import UniverseResolution
from strategies.spec import RiskControlSpec, StrategySpec

from .console import WarningCollector

if TYPE_CHECKING:
    from backtest.engines.contracts import ResolvedExecution
    from core.caching.plan_cache import ExecutionCache
    from data.pit_contract import PitSnapshot
    from strategies.authoring.requirements import StrategyRequirements
    from strategies.descriptor import LoadedStrategyDescriptor
    from strategies.protocol import StrategyLike

    from .runtime_host import RuntimeResources
    from .runtime_request import RuntimeRequest


@dataclass
class RunPreparation:
    """Mutable only while bootstrap resolves this run's business inputs."""

    cfg: AppConfig
    execution: ResolvedExecution | None = None
    execution_policy: ExecutionPolicy | None = None
    spec: StrategySpec | None = None
    strategy: StrategyLike | None = None
    strategy_descriptor: LoadedStrategyDescriptor | None = None
    requirements: StrategyRequirements | None = None
    risk_cfg: RiskControlSpec | None = None
    universe_resolution: UniverseResolution | None = None
    pit_snapshot: PitSnapshot | None = None
    artifact_policy: ArtifactPolicy = ArtifactPolicy.NONE
    stock_code_list: tuple[str, ...] | None = None


@dataclass
class RuntimeContext:
    _inputs: RunPreparation | PreparedBacktest
    start_ts: float
    run_id: str
    output_root: Path
    run_meta_dir: Path
    tag_log_path: Path
    logger: logging.Logger
    raw_print: Callable[..., None]
    warn_collector: WarningCollector
    meta: dict[str, Any] | None = None
    diagnostic_report: dict[str, Any] | None = None
    diagnostic_path: Path | None = None
    event_logger: JsonlRunEventLogger | None = None
    runtime_resources: RuntimeResources | None = None
    engine_catalog: EngineCatalog = field(default_factory=default_engine_catalog)
    _control: RunControl = field(default_factory=RunControl, init=False, repr=False)

    @property
    def preparation(self) -> RunPreparation:
        if not isinstance(self._inputs, RunPreparation):
            raise RuntimeError("session preparation is already complete")
        return self._inputs

    @property
    def prepared(self) -> PreparedBacktest | None:
        return self._inputs if isinstance(self._inputs, PreparedBacktest) else None

    def finish_preparation(self) -> PreparedBacktest:
        inputs = self.preparation
        if inputs.execution_policy is None:
            raise ValueError("session preparation requires an execution policy")
        prepared = prepare_backtest(
            cfg=inputs.cfg,
            execution=inputs.execution,
            spec=inputs.spec,
            execution_policy=inputs.execution_policy,
            risk_cfg=inputs.risk_cfg,
            artifact_policy=inputs.artifact_policy,
            stock_code_list=inputs.stock_code_list,
            universe_resolution=inputs.universe_resolution,
            strategy=inputs.strategy,
            strategy_descriptor=inputs.strategy_descriptor,
            requirements=inputs.requirements,
            pit_snapshot=inputs.pit_snapshot,
        )
        self._inputs = prepared
        return prepared

    def bind_resources(self, resources: RuntimeResources) -> None:
        if self.runtime_resources is not None and self.runtime_resources is not resources:
            raise ValueError("session resources cannot be rebound")
        if resources.request.config is not self.cfg:
            raise ValueError("session context must use its runtime request config")
        control = RunControl.from_runtime_resources(resources)
        self.runtime_resources = resources
        self._control = control

    @property
    def cfg(self) -> AppConfig:
        return self._inputs.cfg

    @property
    def execution(self) -> ResolvedExecution | None:
        return self._inputs.execution

    @property
    def execution_policy(self) -> ExecutionPolicy | None:
        return self._inputs.execution_policy

    @property
    def strategy_spec(self) -> StrategySpec | None:
        return self._inputs.spec

    @property
    def strategy_descriptor(self) -> LoadedStrategyDescriptor | None:
        return self._inputs.strategy_descriptor

    @property
    def strategy_runtime_requirements(self) -> StrategyRequirements | None:
        return self._inputs.requirements

    @property
    def risk_cfg(self) -> RiskControlSpec | None:
        return self._inputs.risk_cfg

    @property
    def universe_resolution(self) -> UniverseResolution | None:
        return self._inputs.universe_resolution

    @property
    def pit_snapshot(self) -> PitSnapshot | None:
        return self._inputs.pit_snapshot

    @property
    def execution_cache(self) -> ExecutionCache | None:
        return self.runtime_resources.execution_cache if self.runtime_resources is not None else None

    @property
    def runtime_request(self) -> RuntimeRequest | None:
        return self.runtime_resources.request if self.runtime_resources is not None else None

    @property
    def control(self) -> RunControl:
        return self._control
