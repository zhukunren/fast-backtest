"""Factor research runtime built on the candidate quant runtime.

Plotting is an optional capability. Importing contracts or evaluation must not
import matplotlib; the existing plotting exports resolve only when requested.
"""
from importlib import import_module
from typing import TYPE_CHECKING, Any

from .contracts import (
    FactorDefinition,
    FactorEvaluationSpec,
    FactorMetrics,
    FactorRunResult,
)
from .config import (
    FACTOR_CONFIG_SCHEMA_VERSION,
    FactorConfig,
    FactorConfigError,
    assert_factor_definition_matches_config,
    bind_factor_definition,
    load_factor_config,
)
from .analysis import build_horizon_decay, build_layer_analysis
from .evaluator import FactorEvaluator
from .causality import verify_factor_prefix_causality, verify_feature_prefix_causality
from .objective import QualificationObjective

if TYPE_CHECKING:
    from .visualization import (
        create_factor_dashboard,
        plot_factor_comparison,
        plot_factor_correlation_matrix,
        plot_ic_time_series,
        plot_layer_returns_heatmap,
    )

_PLOT_EXPORTS = frozenset({
    "create_factor_dashboard",
    "plot_factor_comparison",
    "plot_factor_correlation_matrix",
    "plot_ic_time_series",
    "plot_layer_returns_heatmap",
})


def __getattr__(name: str) -> Any:
    if name not in _PLOT_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(import_module(".visualization", __name__), name)


__all__ = [
    "FactorDefinition",
    "FactorEvaluationSpec",
    "FactorEvaluator",
    "build_horizon_decay",
    "build_layer_analysis",
    "verify_factor_prefix_causality",
    "verify_feature_prefix_causality",
    "FactorMetrics",
    "FactorRunResult",
    "QualificationObjective",
    "FACTOR_CONFIG_SCHEMA_VERSION",
    "FactorConfig",
    "FactorConfigError",
    "assert_factor_definition_matches_config",
    "bind_factor_definition",
    "load_factor_config",
    "create_factor_dashboard",
    "plot_factor_comparison",
    "plot_factor_correlation_matrix",
    "plot_ic_time_series",
    "plot_layer_returns_heatmap",
]
