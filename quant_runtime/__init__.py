"""Candidate unified quantitative research runtime.

The package is intentionally not imported by the production V1 composition
root yet.  It provides the typed, position-aligned contracts used by the
incremental factor-runtime migration.
"""
from .contracts import EvidenceTier, RunContract, UniverseEvidence
from .exceptions import (
    CausalityError,
    ContractError,
    OwnershipError,
    QuantRuntimeError,
)
from .row_space import RowSpace
from .stores import BaseColumnStore, BaseRef, FeatureRef, FeatureStore, LabelRef, LabelStore
from .universe import StaticSnapshotUniverseProvider, UniverseMask
from .cross_section import NeutralizationResult, bucketize, neutralize, rank_average, winsorize, zscore
from .features import (
    ArrayBatchKernel,
    ArrayPanelView,
    CustomKernel,
    FeatureGraph,
    FeatureNodeSpec,
    ParamRef,
    collect_parameter_dependencies,
    resolve_parameter_refs,
)
from .labels import HorizonMap, LabelCompiler, LabelGraph, LabelNodeSpec, TradingCalendar
from .planning import CompiledFeaturePlan, FeatureCompiler, MemoryPlan

__all__ = [
    "ArrayBatchKernel",
    "ArrayPanelView",
    "BaseColumnStore",
    "BaseRef",
    "CompiledFeaturePlan",
    "CustomKernel",
    "CausalityError",
    "ContractError",
    "EvidenceTier",
    "FeatureRef",
    "FeatureGraph",
    "FeatureNodeSpec",
    "FeatureCompiler",
    "FeatureStore",
    "HorizonMap",
    "LabelRef",
    "LabelCompiler",
    "LabelGraph",
    "LabelNodeSpec",
    "LabelStore",
    "MemoryPlan",
    "NeutralizationResult",
    "OwnershipError",
    "ParamRef",
    "QuantRuntimeError",
    "RowSpace",
    "RunContract",
    "StaticSnapshotUniverseProvider",
    "TradingCalendar",
    "UniverseEvidence",
    "UniverseMask",
    "bucketize",
    "collect_parameter_dependencies",
    "neutralize",
    "resolve_parameter_refs",
    "rank_average",
    "winsorize",
    "zscore",
]
