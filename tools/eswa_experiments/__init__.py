"""Executable research contracts for the ESWA experiment protocol."""

from pathlib import Path as _Path

__path__.append(str(_Path(__file__).resolve().parents[2] / "research" / "eswa_experiments"))

from .analysis import extract_results
from .audit import audit_protocol
from .dsl import DEFAULT_GRAMMAR, StrategyDslSpec, compile_strategy, sample_strategy
from .freeze import freeze_candidate, run_frozen_oos
from .objectives import ObjectiveSpec, evaluate_objectives, summarize_metrics, turnover_from_execution
from .operators import build_operator
from .protocol import ExperimentProtocol, ProtocolError, load_protocol, stable_input_identity
from .statistics import (
    benjamini_hochberg_adjust,
    bonferroni_adjust,
    holm_adjust,
    mcnemar_exact,
    paired_bootstrap,
    paired_gap_bootstrap,
)
from .trajectory import TrajectoryEvent, TrajectoryWriter

__all__ = [
    "DEFAULT_GRAMMAR",
    "ExperimentProtocol",
    "ObjectiveSpec",
    "ProtocolError",
    "StrategyDslSpec",
    "TrajectoryEvent",
    "TrajectoryWriter",
    "audit_protocol",
    "benjamini_hochberg_adjust",
    "bonferroni_adjust",
    "build_operator",
    "compile_strategy",
    "extract_results",
    "evaluate_objectives",
    "load_protocol",
    "holm_adjust",
    "mcnemar_exact",
    "paired_bootstrap",
    "paired_gap_bootstrap",
    "freeze_candidate",
    "run_frozen_oos",
    "sample_strategy",
    "stable_input_identity",
    "summarize_metrics",
    "turnover_from_execution",
]
