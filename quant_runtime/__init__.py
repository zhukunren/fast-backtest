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
from .features import CustomKernel, FeatureGraph, FeatureNodeSpec
from .labels import HorizonMap, LabelCompiler, LabelGraph, LabelNodeSpec, TradingCalendar
from .planning import CompiledFeaturePlan, FeatureCompiler, MemoryPlan

__all__ = [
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
    "QuantRuntimeError",
    "RowSpace",
    "RunContract",
    "StaticSnapshotUniverseProvider",
    "TradingCalendar",
    "UniverseEvidence",
    "UniverseMask",
    "bucketize",
    "neutralize",
    "rank_average",
    "winsorize",
    "zscore",
]
