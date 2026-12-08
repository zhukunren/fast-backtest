"""Value-based factor template - valuation and fundamental indicators."""

from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef

FACTOR_NAME = "value_template"
FACTOR_PERIODS = 60
UNIVERSE_MODE = "static_snapshot"
UNIVERSE_PREFIXES = ("300", "301", "688")
UNIVERSE_LABEL = "创业板 + 科创板"


def build_factor():
    """Build a simple value factor based on technical proxies.

    Value hypotheses:
    - Mean reversion: stocks that fell more tend to recover
    - Price-to-past-high ratio as technical value indicator
    - Oversold conditions predict rebounds

    Note: True fundamental value factors require financial statement data
    which is not yet exposed in the base field set. This template uses
    technical proxies as a placeholder.

    Customize:
    - Add PE ratio, PB ratio when fundamental fields are available
    - Use price-to-moving-average as value proxy
    - Combine with quality factors for better value signals
    """
    graph = FeatureGraph()

    close = BaseRef("close")
    high = BaseRef("high")

    # Calculate 60-day maximum price
    high_60 = graph.add(
        "rolling_max",
        (high,),
        output_name="high_60",
        node_id="high_60",
        params={"window": FACTOR_PERIODS, "min_periods": max(1, FACTOR_PERIODS // 2)},
        lookback=FACTOR_PERIODS,
        warmup=FACTOR_PERIODS,
        scope="stock",
    )

    # Calculate distance from 60-day high (technical "value" proxy)
    # Lower values = closer to recent high (more expensive)
    # Higher values = further from high (potential value)
    distance_from_high = graph.add(
        "subtract",
        (high_60, close),
        output_name="distance_from_high",
        node_id="distance_from_high",
        lookback=FACTOR_PERIODS,
        warmup=FACTOR_PERIODS,
        scope="stock",
    )

    pct_from_high = graph.add(
        "divide",
        (distance_from_high, high_60),
        output_name="pct_from_high",
        node_id="pct_from_high",
        lookback=FACTOR_PERIODS,
        warmup=FACTOR_PERIODS,
        scope="stock",
    )

    definition = FactorDefinition(
        name=FACTOR_NAME,
        primary=pct_from_high,
        direction=1,  # 1 = long stocks further from high (value/oversold)
        universe_prefixes=UNIVERSE_PREFIXES,
        preprocessing=("winsorize", "zscore"),
        evaluation=FactorEvaluationSpec(
            horizons=(5, 10, 20),  # Value factors typically have longer horizons
            quantiles=5,
            minimum_breadth=5,
        ),
        family="value",
        title="技术价值因子（距离高点）",
        hypothesis="距离近期高点较远的股票可能被低估，存在均值回归机会。",
        source_version="template-v1",
        feature=f"(rolling_max(high, {FACTOR_PERIODS}) - close) / rolling_max(high, {FACTOR_PERIODS})",
        universe_mode=UNIVERSE_MODE,
        universe_label=UNIVERSE_LABEL,
        start_date="",
        end_date="",
        read_lookback=FACTOR_PERIODS,
        label_tail=20,
        observation_time="close",
        decision_time="next_open",
        label_price="close",
        objective_horizon=10,
        qualification_thresholds={},
    )

    return graph, definition


FACTOR_FACTORY = build_factor
