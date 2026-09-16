"""Volume-based factor template - trading volume and liquidity indicators."""
from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef


FACTOR_NAME = "volume_template"
FACTOR_PERIODS = 20
UNIVERSE_MODE = "static_snapshot"
UNIVERSE_PREFIXES = ("300", "301", "688")
UNIVERSE_LABEL = "创业板 + 科创板"


def build_factor():
    """Build a volume-based factor.

    Volume hypotheses:
    - High relative volume indicates strong conviction
    - Volume surge may predict future returns
    - Low liquidity may indicate risk or opportunity

    Customize:
    - Change rolling window for volume average
    - Use turnover_rate instead of volume
    - Add volume-price correlation features
    - Combine with momentum for confirmation
    """
    graph = FeatureGraph()

    # Base fields
    volume = BaseRef("volume")

    # Calculate volume ratio: current volume / 20-day average volume
    # Values > 1 = above-average volume
    volume_avg = graph.add(
        "rolling_mean",
        (volume,),
        output_name="volume_avg_20",
        node_id="volume_avg_20",
        params={"window": FACTOR_PERIODS, "min_periods": max(1, FACTOR_PERIODS // 2)},
        lookback=FACTOR_PERIODS,
        warmup=FACTOR_PERIODS,
        scope="stock",
    )

    volume_ratio = graph.add(
        "divide",
        (volume, volume_avg),
        output_name="volume_ratio",
        node_id="volume_ratio",
        lookback=FACTOR_PERIODS,
        warmup=FACTOR_PERIODS,
        scope="stock",
    )

    definition = FactorDefinition(
        name=FACTOR_NAME,
        primary=volume_ratio,
        direction=1,  # 1 = long high volume, -1 = long low volume
        universe_prefixes=UNIVERSE_PREFIXES,
        preprocessing=("winsorize",),  # Remove outliers
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10),
            quantiles=5,
            minimum_breadth=5,
        ),
        family="volume",
        title="成交量相对强度",
        hypothesis="当前成交量相对历史均值更高的股票可能表现更好（成交量确认效应）。",
        source_version="template-v1",
        feature=f"volume / rolling_mean(volume, {FACTOR_PERIODS})",
        universe_mode=UNIVERSE_MODE,
        universe_label=UNIVERSE_LABEL,
        start_date="",
        end_date="",
        read_lookback=FACTOR_PERIODS,
        label_tail=10,
        observation_time="close",
        decision_time="next_open",
        label_price="close",
        objective_horizon=5,
    )

    return graph, definition


FACTOR_FACTORY = build_factor
