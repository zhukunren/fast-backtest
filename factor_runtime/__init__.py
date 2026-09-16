"""Factor research runtime built on the candidate quant runtime."""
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
from .visualization import (
    create_factor_dashboard,
    plot_factor_comparison,
    plot_factor_correlation_matrix,
    plot_ic_time_series,
    plot_layer_returns_heatmap,
)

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
