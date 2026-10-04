"""Momentum factor template - price-based momentum indicators."""

from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef

FACTOR_NAME = "momentum_template"
FACTOR_PERIODS = 20
UNIVERSE_MODE = "static_snapshot"
UNIVERSE_PREFIXES = ("300", "301", "688")  # ChiNext + STAR
UNIVERSE_LABEL = "创业板 + 科创板"


def build_factor():
    """Build a momentum factor based on N-period price change.

    Momentum hypothesis:
    - Stocks with higher recent returns tend to continue outperforming
    - Cross-sectional momentum persists over short to medium horizons

    Customize:
    - Change `periods` to adjust lookback window (5, 10, 20, 60, etc.)
    - Change `direction` to -1 for reversal factors
    - Add preprocessing like rank_average or winsorize
    - Adjust evaluation horizons to match your hypothesis
    """
    graph = FeatureGraph()

    # Base price field
    close = BaseRef("close")

    # Calculate N-period momentum
    # Positive values = price increased over past N days
    momentum = graph.add(
        "pct_change",
        (close,),
        output_name="momentum",
        node_id="momentum",
        params={"periods": FACTOR_PERIODS},
        lookback=FACTOR_PERIODS,
        warmup=FACTOR_PERIODS,
        scope="stock",  # Stock-level feature, no cross-sectional dependencies
    )

    # Factor definition
    definition = FactorDefinition(
        name=FACTOR_NAME,
        primary=momentum,
        direction=1,  # 1 = long high momentum, -1 = long low momentum (reversal)
        universe_prefixes=UNIVERSE_PREFIXES,
        preprocessing=(),  # Options: ("rank_average",), ("winsorize",), ("zscore",)
        neutralization={},  # Example: {"min_samples": 3} with exposure_refs
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10, 20),  # Predict 1-day, 5-day, 10-day, 20-day returns
            quantiles=5,  # Split into 5 buckets (quintiles)
            minimum_breadth=5,  # Need at least 5 stocks per day
        ),
        family="momentum",
        title="动量因子模板",
        hypothesis="过去 N 个交易日收益率更高的股票在未来继续表现更好（动量效应）。",
        source_version="template-v1",
        # Repeated declarations for config drift detection
        feature="close.pct_change(N)",
        universe_mode=UNIVERSE_MODE,
        universe_label=UNIVERSE_LABEL,
        start_date="",
        end_date="",
        read_lookback=FACTOR_PERIODS,
        label_tail=20,
        observation_time="close",
        decision_time="next_open",
        label_price="close",
        objective_horizon=5,
        qualification_thresholds={},
        qualification_comparison="strict",
    )

    return graph, definition


FACTOR_FACTORY = build_factor
