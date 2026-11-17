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
    AccountModel,
    DecisionKind,
    DecisionSource,
    EngineDefinition,
    ExecutionProfile,
    PortfolioEngine,
    ResolvedExecution,
    resolve_execution,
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

    @property
    def account_model(self) -> AccountModel:
        return self.definition.account_model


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


@dataclass(frozen=True, slots=True, init=False)
class EngineCatalog:
    """One frozen composition root for definitions and their matching factories."""

    registrations: Mapping[str, EngineRegistration]
    definitions: Mapping[str, EngineDefinition]

    def __init__(self, registrations: Iterable[EngineRegistration]) -> None:
        entries = build_engine_registry(registrations)
        object.__setattr__(self, "registrations", entries)
        object.__setattr__(
            self, "definitions", MappingProxyType({key: value.definition for key, value in entries.items()})
        )

    def resolve(self, engine_id: object, run_mode: object) -> ResolvedExecution:
        return resolve_execution(engine_id, run_mode, definitions=self.definitions)

    def compose(self, engine_id: object, *, execution: ResolvedExecution | None = None) -> PortfolioEngine:
        normalized = normalize_portfolio_engine(engine_id)
        try:
            registration = self.registrations[normalized]
        except KeyError as exc:
            raise DataValidationError(f"unsupported portfolio engine {normalized!r}") from exc
        if execution is not None:
            self.validate_execution(execution, engine_id=normalized)
        engine = registration.factory()
        if normalize_portfolio_engine(getattr(engine, "engine_id", None)) != registration.engine_id:
            raise DataValidationError(f"engine factory identity mismatch for {registration.engine_id!r}")
        if any(profile.supports_reentry_rebalance for profile in registration.profiles.values()) and not bool(
            getattr(engine, "supports_reentry_rebalance", False)
        ):
            raise DataValidationError("engine factory does not implement declared reentry rebalance support")
        return engine

    def validate_execution(self, execution: ResolvedExecution, *, engine_id: object) -> None:
        normalized = normalize_portfolio_engine(engine_id)
        definition = self.definitions.get(normalized)
        if execution.data_scope == "single_stock":
            if execution.api_version != 1 or definition is not None and definition.uses_strategy_weights:
                raise DataValidationError("target_weight strategy does not support single mode or execution version")
            return
        if definition is None or (
            execution.engine_id != normalized
            or execution.api_version != definition.api_version
            or execution.decision_kind != definition.decision_kind
            or execution.decision_source != definition.decision_source
            or definition.profiles.get(execution.run_mode) != execution.profile
        ):
            raise DataValidationError("prepared execution does not match the composition catalog")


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


def default_engine_catalog() -> EngineCatalog:
    return EngineCatalog(ENGINE_REGISTRY.values())


def compose_engine(
    engine_id: object, *, catalog: EngineCatalog | None = None, execution: ResolvedExecution | None = None
) -> PortfolioEngine:
    return (catalog if catalog is not None else default_engine_catalog()).compose(engine_id, execution=execution)


__all__ = [
    "ENGINE_IDS",
    "ENGINE_REGISTRY",
    "DecisionKind",
    "DecisionSource",
    "EngineFactory",
    "EngineCatalog",
    "EngineRegistration",
    "build_engine_registry",
    "compose_broker_preset",
    "compose_engine",
    "compose_fixed_rebalance_preset",
    "compose_legacy_preset",
    "compose_slot_broker_preset",
    "compose_slot_preset",
    "compose_target_weight_preset",
    "default_engine_catalog",
    "engine_registration",
]
