"""Static V1 portfolio-engine composition surface."""

from .contracts import (
    AssessmentSource,
    CalculationPolicy,
    EngineRequest,
    EngineResult,
    EngineRuntimeConfig,
    EngineServices,
    EngineSpec,
    ExecutionProfile,
    LedgerAssessmentSource,
    ResolvedExecution,
    RunSpec,
    SegmentAssessmentSource,
    resolve_execution,
)
from .registry import ENGINE_IDS, ENGINE_REGISTRY, EngineRegistration, compose_engine, engine_registration

__all__ = [
    "AssessmentSource",
    "CalculationPolicy",
    "EngineRequest",
    "EngineResult",
    "EngineRuntimeConfig",
    "EngineServices",
    "EngineSpec",
    "ExecutionProfile",
    "ENGINE_IDS",
    "ENGINE_REGISTRY",
    "EngineRegistration",
    "LedgerAssessmentSource",
    "ResolvedExecution",
    "RunSpec",
    "SegmentAssessmentSource",
    "compose_engine",
    "engine_registration",
    "resolve_execution",
]
