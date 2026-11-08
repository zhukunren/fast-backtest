"""Explicit request/result contracts for statically composed V1 engines."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal, Mapping, Protocol, TypeAlias

import pandas as pd

if TYPE_CHECKING:
    from backtest.panel_native import QuoteStore
    from config.models import (
        AppConfig,
        PerformanceConfig,
        PortfolioConfig,
        RunConfig,
        TradeConstraintConfig,
        TransactionCostConfig,
    )
    from core.execution_policy import ExecutionPolicy
    from strategies.spec import RiskControlSpec, StrategySpec

from backtest.decisions import Decision
from backtest.result import ExecutionArtifacts
from core.enums import EngineId, normalize_portfolio_engine
from core.exceptions import DataValidationError

AccountModel = Literal["single_stock", "close_returns", "cash_slots", "shared_cash"]
CalculationKind = Literal["single", "segments", "aggregate", "ledger", "rebalance"]
ReportKind = Literal["single", "curve", "signal_assessment", "ledger_assessment"]
DecisionKind = Literal["signal", "target_weight"]
DecisionSource = Literal["config", "strategy"]


@dataclass(frozen=True, slots=True)
class CalculationPolicy:
    """Financial work requested of an engine, independent of the report."""

    account_model: AccountModel
    kind: CalculationKind

    def __post_init__(self) -> None:
        allowed = {
            "single_stock": {"single"},
            "close_returns": {"segments", "aggregate"},
            "cash_slots": {"segments", "aggregate", "ledger"},
            "shared_cash": {"ledger", "rebalance"},
        }
        if self.kind not in allowed.get(self.account_model, set()):
            raise ValueError(f"invalid calculation policy: {self.account_model}/{self.kind}")

    @property
    def accounting_mode(self) -> Literal["close", "cash"]:
        if self.account_model == "close_returns":
            return "close"
        if self.account_model == "cash_slots":
            return "cash"
        raise DataValidationError("segment accounting requires close_returns or cash_slots")

    @property
    def execution_kind(self) -> str:
        if self.kind in {"segments", "aggregate"}:
            return "vectorized"
        return self.kind

    def require(self, account_model: AccountModel, kind: CalculationKind) -> None:
        if (self.account_model, self.kind) != (account_model, kind):
            raise DataValidationError(f"engine requires calculation policy {account_model}/{kind}")


@dataclass(frozen=True, slots=True)
class ExecutionProfile:
    calculation: CalculationPolicy
    report_kind: ReportKind

    def __post_init__(self) -> None:
        if not isinstance(self.calculation, CalculationPolicy):
            raise ValueError("execution profile requires a calculation policy")
        calculation = self.calculation
        allowed = {
            "single": calculation.kind == "single",
            "curve": calculation.kind in {"aggregate", "ledger", "rebalance"},
            "signal_assessment": calculation.account_model in {"close_returns", "cash_slots"},
            "ledger_assessment": calculation.account_model == "shared_cash" and calculation.kind == "ledger",
        }
        if not allowed.get(self.report_kind, False):
            raise ValueError("report kind is incompatible with calculation policy")

    @property
    def run_mode(self) -> str:
        return "assess" if self.report_kind in {"signal_assessment", "ledger_assessment"} else self.report_kind


@dataclass(frozen=True, slots=True)
class ResolvedExecution:
    """One prepared route; legacy engine/mode strings are resolved only once."""

    engine_id: str | None
    data_scope: Literal["single_stock", "universe"]
    decision_kind: DecisionKind
    decision_source: DecisionSource
    profile: ExecutionProfile

    def __post_init__(self) -> None:
        if self.decision_kind not in {"signal", "target_weight"} or self.decision_source not in {"config", "strategy"}:
            raise ValueError("resolved execution has an invalid decision contract")
        if self.data_scope == "single_stock":
            if self.engine_id is not None or self.profile.report_kind != "single":
                raise ValueError("single-stock execution cannot select a portfolio engine")
            if (self.decision_kind, self.decision_source) != ("signal", "strategy"):
                raise ValueError("single-stock execution requires strategy signals")
        elif self.data_scope != "universe" or not self.engine_id or self.profile.report_kind == "single":
            raise ValueError("portfolio execution requires a universe and an engine")

    @property
    def calculation(self) -> CalculationPolicy:
        return self.profile.calculation

    @property
    def report_kind(self) -> ReportKind:
        return self.profile.report_kind

    @property
    def run_mode(self) -> str:
        return self.profile.run_mode

    def to_dict(self) -> dict[str, object]:
        return {
            "engine_id": self.engine_id,
            "data_scope": self.data_scope,
            "decision_kind": self.decision_kind,
            "decision_source": self.decision_source,
            "account_model": self.calculation.account_model,
            "calculation_kind": self.calculation.kind,
            "report_kind": self.report_kind,
        }


_SUPPORTED_MODES = frozenset({"curve", "assess"})
_ENGINE_ID_RE = re.compile(r"[a-z][a-z0-9_]*\Z")

CLOSE_AGGREGATE = CalculationPolicy("close_returns", "aggregate")
CASH_AGGREGATE = CalculationPolicy("cash_slots", "aggregate")
CASH_LEDGER = CalculationPolicy("cash_slots", "ledger")
SHARED_LEDGER = CalculationPolicy("shared_cash", "ledger")
SHARED_REBALANCE = CalculationPolicy("shared_cash", "rebalance")


@dataclass(frozen=True, slots=True)
class EngineDefinition:
    engine_id: str
    api_version: int
    decision_kind: DecisionKind
    decision_source: DecisionSource
    profiles: Mapping[str, ExecutionProfile]

    def __post_init__(self) -> None:
        normalized = normalize_portfolio_engine(self.engine_id)
        if normalized != self.engine_id or not _ENGINE_ID_RE.fullmatch(self.engine_id):
            raise ValueError(f"engine id must be normalized: {self.engine_id!r}")
        if not isinstance(self.api_version, int) or isinstance(self.api_version, bool):
            raise ValueError(f"engine {self.engine_id!r} has an invalid API version")
        if self.api_version <= 0:
            raise ValueError(f"engine {self.engine_id!r} has a non-positive API version")
        if not self.profiles or not self.profiles.keys() <= _SUPPORTED_MODES:
            raise ValueError(f"engine {self.engine_id!r} has invalid supported modes")
        if any(not isinstance(profile, ExecutionProfile) for profile in self.profiles.values()):
            raise ValueError(f"engine {self.engine_id!r} has invalid execution profiles")
        if any(mode != profile.run_mode for mode, profile in self.profiles.items()):
            raise ValueError(f"engine {self.engine_id!r} has inconsistent report modes")
        object.__setattr__(self, "profiles", MappingProxyType(dict(self.profiles)))
        if self.decision_kind not in {"signal", "target_weight"}:
            raise ValueError(f"engine {self.engine_id!r} has an invalid decision kind")
        if self.decision_source not in {"config", "strategy"}:
            raise ValueError(f"engine {self.engine_id!r} has an invalid decision source")
        models = {profile.calculation.account_model for profile in self.profiles.values()}
        if len(models) != 1:
            raise ValueError(f"engine {self.engine_id!r} has inconsistent capabilities")
        if self.decision_kind == "target_weight":
            expected_modes = (
                frozenset({"curve", "assess"}) if self.decision_source == "strategy" else frozenset({"curve"})
            )
            if self.supported_modes != expected_modes:
                raise ValueError(f"target-weight engine {self.engine_id!r} has inconsistent capabilities")
            expected_execution = "rebalance" if self.decision_source == "config" else "ledger"
            if models != {"shared_cash"} or self.execution_kinds != frozenset({expected_execution}):
                raise ValueError(f"target-weight engine {self.engine_id!r} has inconsistent execution kinds")
        elif (
            not self.requires_strategy
            or not models <= {"close_returns", "cash_slots", "shared_cash"}
            or "rebalance" in self.execution_kinds
        ):
            raise ValueError(f"signal engine {self.engine_id!r} has inconsistent capabilities")

    @property
    def supported_modes(self) -> frozenset[str]:
        return frozenset(self.profiles)

    @property
    def execution_kinds(self) -> frozenset[str]:
        return frozenset(profile.calculation.execution_kind for profile in self.profiles.values())

    @property
    def requires_strategy(self) -> bool:
        return self.decision_source == "strategy"


_DEFINITIONS = (
    EngineDefinition(
        engine_id=EngineId.LEGACY.value,
        api_version=1,
        decision_kind="signal",
        decision_source="strategy",
        profiles={
            "curve": ExecutionProfile(CLOSE_AGGREGATE, "curve"),
            "assess": ExecutionProfile(CalculationPolicy("close_returns", "segments"), "signal_assessment"),
        },
    ),
    EngineDefinition(
        engine_id=EngineId.SLOT.value,
        api_version=1,
        decision_kind="signal",
        decision_source="strategy",
        profiles={
            "curve": ExecutionProfile(CASH_AGGREGATE, "curve"),
            "assess": ExecutionProfile(CalculationPolicy("cash_slots", "segments"), "signal_assessment"),
        },
    ),
    EngineDefinition(
        engine_id=EngineId.SLOT_BROKER.value,
        api_version=1,
        decision_kind="signal",
        decision_source="strategy",
        profiles={
            "curve": ExecutionProfile(CASH_LEDGER, "curve"),
            "assess": ExecutionProfile(CalculationPolicy("cash_slots", "segments"), "signal_assessment"),
        },
    ),
    EngineDefinition(
        engine_id=EngineId.BROKER.value,
        api_version=1,
        decision_kind="signal",
        decision_source="strategy",
        profiles={
            "curve": ExecutionProfile(SHARED_LEDGER, "curve"),
            "assess": ExecutionProfile(SHARED_LEDGER, "ledger_assessment"),
        },
    ),
    EngineDefinition(
        engine_id=EngineId.FIXED_REBALANCE.value,
        api_version=1,
        decision_kind="target_weight",
        decision_source="config",
        profiles={"curve": ExecutionProfile(SHARED_REBALANCE, "curve")},
    ),
    EngineDefinition(
        engine_id=EngineId.TARGET_WEIGHT.value,
        api_version=1,
        decision_kind="target_weight",
        decision_source="strategy",
        profiles={
            "curve": ExecutionProfile(SHARED_LEDGER, "curve"),
            "assess": ExecutionProfile(SHARED_LEDGER, "ledger_assessment"),
        },
    ),
)

ENGINE_DEFINITIONS: Mapping[str, EngineDefinition] = MappingProxyType(
    {definition.engine_id: definition for definition in _DEFINITIONS}
)


def resolve_execution(engine_id: object, run_mode: object) -> ResolvedExecution:
    mode = str(run_mode or "curve").strip().casefold()
    normalized = normalize_portfolio_engine(engine_id)
    if mode == "single":
        if normalized == EngineId.TARGET_WEIGHT.value:
            raise DataValidationError("target_weight strategy does not support single mode")
        return ResolvedExecution(
            engine_id=None,
            data_scope="single_stock",
            decision_kind="signal",
            decision_source="strategy",
            profile=ExecutionProfile(CalculationPolicy("single_stock", "single"), "single"),
        )
    if mode not in _SUPPORTED_MODES:
        raise DataValidationError(f"unsupported run mode: {mode!r}")
    try:
        definition = ENGINE_DEFINITIONS[normalized]
    except KeyError as exc:
        raise DataValidationError(
            f"unsupported portfolio engine {normalized!r}; expected one of {tuple(ENGINE_DEFINITIONS)}"
        ) from exc
    if mode not in definition.profiles:
        expected = "/".join(sorted(definition.supported_modes, key=str.casefold))
        raise DataValidationError(f"{normalized} only supports {expected} mode")
    return ResolvedExecution(
        engine_id=definition.engine_id,
        data_scope="universe",
        decision_kind=definition.decision_kind,
        decision_source=definition.decision_source,
        profile=definition.profiles[mode],
    )


@dataclass(frozen=True, slots=True)
class RunSpec:
    start_time: str
    end_time: str


@dataclass(frozen=True, slots=True)
class EngineRuntimeConfig:
    run: RunConfig
    performance: PerformanceConfig
    portfolio: PortfolioConfig
    transaction_cost: TransactionCostConfig
    trade_constraints: TradeConstraintConfig

    @classmethod
    def from_app_config(cls, cfg: AppConfig) -> EngineRuntimeConfig:
        return cls(
            run=cfg.run,
            performance=cfg.performance,
            portfolio=cfg.portfolio,
            transaction_cost=cfg.transaction_cost,
            trade_constraints=cfg.trade_constraints,
        )


@dataclass(frozen=True, slots=True)
class EngineSpec:
    engine_id: str
    calculation: CalculationPolicy
    runtime_config: EngineRuntimeConfig
    strategy_spec: StrategySpec | None


@dataclass(frozen=True, slots=True)
class EngineServices:
    net_value_runtime: object | None = None
    logger: Any = None
    run_id: str | None = None
    cancellation_check: Callable[[], None] | None = None

    def check_cancelled(self) -> None:
        if self.cancellation_check is not None:
            self.cancellation_check()


@dataclass(frozen=True, slots=True)
class SegmentAssessmentSource:
    trading_frames: Mapping[str, pd.DataFrame]
    accounting_mode: Literal["close", "cash"]
    quote_store: QuoteStore | None = None


@dataclass(frozen=True, slots=True)
class LedgerAssessmentSource:
    equity_curve: pd.DataFrame | None
    fills_df: pd.DataFrame
    risk_fills_df: pd.DataFrame
    trade_segments_df: pd.DataFrame | None = None


AssessmentSource: TypeAlias = SegmentAssessmentSource | LedgerAssessmentSource


@dataclass(frozen=True, slots=True)
class EngineRequest:
    run_spec: RunSpec
    engine_spec: EngineSpec
    decision: Decision
    execution_policy: ExecutionPolicy
    risk_policy: RiskControlSpec
    services: EngineServices


@dataclass(frozen=True, slots=True)
class EngineResult:
    engine_id: str
    execution: ExecutionArtifacts
    diagnostics: dict[str, object]
    assessment_source: AssessmentSource | None = None


class PortfolioEngine(Protocol):
    engine_id: str

    def run(self, request: EngineRequest) -> EngineResult: ...


__all__ = [
    "AccountModel",
    "AssessmentSource",
    "CalculationKind",
    "CalculationPolicy",
    "DecisionKind",
    "DecisionSource",
    "ENGINE_DEFINITIONS",
    "EngineDefinition",
    "EngineRequest",
    "EngineResult",
    "EngineRuntimeConfig",
    "EngineServices",
    "EngineSpec",
    "ExecutionProfile",
    "LedgerAssessmentSource",
    "PortfolioEngine",
    "ReportKind",
    "ResolvedExecution",
    "RunSpec",
    "SegmentAssessmentSource",
    "resolve_execution",
]
