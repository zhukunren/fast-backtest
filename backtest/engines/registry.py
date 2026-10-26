"""Immutable registry for the built-in V1 portfolio engines."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable, Iterable, Mapping, cast

from core.enums import EngineId, normalize_portfolio_engine
from core.exceptions import DataValidationError

from .contracts import (
    CASH_AGGREGATE,
    CASH_LEDGER,
    CLOSE_AGGREGATE,
    ENGINE_DEFINITIONS,
    DecisionKind,
    DecisionSource,
    EngineDefinition,
    ExecutionProfile,
    PortfolioEngine,
)

EngineFactory = Callable[[], PortfolioEngine]


@dataclass(frozen=True, slots=True)
class EngineRegistration:
    definition: EngineDefinition
    factory: EngineFactory

    def __post_init__(self) -> None:
        if not isinstance(self.definition, EngineDefinition):
            raise ValueError("engine registration requires an execution definition")
        if not callable(self.factory):
            raise ValueError(f"engine {self.engine_id!r} has no callable factory")

    @property
    def engine_id(self) -> str:
        return self.definition.engine_id

    @property
    def api_version(self) -> int:
        return self.definition.api_version

    @property
    def decision_kind(self) -> DecisionKind:
        return self.definition.decision_kind

    @property
    def decision_source(self) -> DecisionSource:
        return self.definition.decision_source

    @property
    def profiles(self) -> Mapping[str, ExecutionProfile]:
        return self.definition.profiles

    @property
    def supported_modes(self) -> frozenset[str]:
        return self.definition.supported_modes

    @property
    def execution_kinds(self) -> frozenset[str]:
        return self.definition.execution_kinds

    @property
    def requires_strategy(self) -> bool:
        return self.definition.requires_strategy


def compose_legacy_preset() -> PortfolioEngine:
    from .vectorized import VectorizedPreset

    return cast(PortfolioEngine, VectorizedPreset("legacy", CLOSE_AGGREGATE))


def compose_slot_preset() -> PortfolioEngine:
    from .vectorized import VectorizedPreset

    return cast(PortfolioEngine, VectorizedPreset("slot", CASH_AGGREGATE))


def compose_slot_broker_preset() -> PortfolioEngine:
    from .vectorized import VectorizedPreset

    return cast(PortfolioEngine, VectorizedPreset("slot_broker", CASH_LEDGER))


def compose_broker_preset() -> PortfolioEngine:
    from .broker import BrokerPreset

    return cast(PortfolioEngine, BrokerPreset())


def compose_fixed_rebalance_preset() -> PortfolioEngine:
    from .rebalance import FixedRebalancePreset

    return cast(PortfolioEngine, FixedRebalancePreset())


def compose_target_weight_preset() -> PortfolioEngine:
    from .target_weight import TargetWeightPreset

    return cast(PortfolioEngine, TargetWeightPreset())


def build_engine_registry(registrations: Iterable[EngineRegistration]) -> Mapping[str, EngineRegistration]:
    registry: dict[str, EngineRegistration] = {}
    for registration in registrations:
        if not isinstance(registration, EngineRegistration):
            raise ValueError(f"engine registry contains an invalid registration: {registration!r}")
        if registration.engine_id in registry:
            raise ValueError(f"duplicate engine id: {registration.engine_id!r}")
        registry[registration.engine_id] = registration
    if not registry:
        raise ValueError("engine registry cannot be empty")
    return MappingProxyType(registry)


_REGISTRATIONS = (
    EngineRegistration(ENGINE_DEFINITIONS[EngineId.LEGACY.value], compose_legacy_preset),
    EngineRegistration(ENGINE_DEFINITIONS[EngineId.SLOT.value], compose_slot_preset),
    EngineRegistration(ENGINE_DEFINITIONS[EngineId.SLOT_BROKER.value], compose_slot_broker_preset),
    EngineRegistration(ENGINE_DEFINITIONS[EngineId.BROKER.value], compose_broker_preset),
    EngineRegistration(ENGINE_DEFINITIONS[EngineId.FIXED_REBALANCE.value], compose_fixed_rebalance_preset),
    EngineRegistration(ENGINE_DEFINITIONS[EngineId.TARGET_WEIGHT.value], compose_target_weight_preset),
)

ENGINE_REGISTRY = build_engine_registry(_REGISTRATIONS)
ENGINE_IDS = tuple(ENGINE_REGISTRY)
if ENGINE_IDS != tuple(ENGINE_DEFINITIONS):
    raise ValueError("engine factories must cover every execution definition in declaration order")


def engine_registration(engine_id: object) -> EngineRegistration:
    normalized = normalize_portfolio_engine(engine_id)
    try:
        return ENGINE_REGISTRY[normalized]
    except KeyError as exc:
        raise DataValidationError(f"unsupported portfolio engine {normalized!r}; expected one of {ENGINE_IDS}") from exc


def compose_engine(engine_id: object) -> PortfolioEngine:
    registration = engine_registration(engine_id)
    engine = registration.factory()
    if normalize_portfolio_engine(getattr(engine, "engine_id", None)) != registration.engine_id:
        raise DataValidationError(f"engine factory identity mismatch for {registration.engine_id!r}")
    return engine


__all__ = [
    "ENGINE_IDS",
    "ENGINE_REGISTRY",
    "DecisionKind",
    "DecisionSource",
    "EngineFactory",
    "EngineRegistration",
    "build_engine_registry",
    "compose_broker_preset",
    "compose_engine",
    "compose_fixed_rebalance_preset",
    "compose_legacy_preset",
    "compose_slot_broker_preset",
    "compose_slot_preset",
    "compose_target_weight_preset",
    "engine_registration",
]
