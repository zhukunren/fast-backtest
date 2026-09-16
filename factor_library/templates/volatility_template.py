"""Volatility-based factor template - risk and volatility indicators."""
from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef


FACTOR_NAME = "volatility_template"
FACTOR_PERIODS = 20
UNIVERSE_MODE = "static_snapshot"
UNIVERSE_PREFIXES = ("300", "301", "688")
UNIVERSE_LABEL = "创业板 + 科创板"


def build_factor():
    """Build a volatility-based factor.

    Volatility hypotheses:
    - Low volatility anomaly: stable stocks outperform
    - High volatility may indicate lottery-like stocks with poor returns
    - Volatility timing: shifts in volatility predict returns

    Customize:
    - Change window for volatility calculation
    - Use different price fields (close, high-low range)
    - Combine with momentum for risk-adjusted signals
    - Try realized volatility vs implied volatility spreads
    """
    graph = FeatureGraph()

    # Calculate daily returns
    close = BaseRef("close")

    returns = graph.add(
        "pct_change",
        (close,),
        output_name="returns",
        node_id="returns",
        params={"periods": 1},
        lookback=1,
        warmup=1,
        scope="stock",
    )

    # Calculate 20-day realized volatility (standard deviation of returns)
    volatility = graph.add(
        "rolling_std",
        (returns,),
        output_name="volatility_20",
        node_id="volatility_20",
        params={"window": FACTOR_PERIODS, "min_periods": max(1, FACTOR_PERIODS // 2)},
        lookback=FACTOR_PERIODS + 1,
        warmup=FACTOR_PERIODS + 1,
        scope="stock",
    )

    definition = FactorDefinition(
        name=FACTOR_NAME,
        primary=volatility,
        direction=-1,  # -1 = long low volatility (low volatility anomaly)
        universe_prefixes=UNIVERSE_PREFIXES,
        preprocessing=("winsorize", "zscore"),  # Remove outliers and standardize
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10, 20),
            quantiles=5,
            minimum_breadth=5,
        ),
        family="volatility",
        title="历史波动率因子",
        hypothesis="波动率较低的股票可能获得更高的风险调整收益（低波动异象）。",
        source_version="template-v1",
        feature=f"rolling_std(close.pct_change(1), {FACTOR_PERIODS})",
        universe_mode=UNIVERSE_MODE,
        universe_label=UNIVERSE_LABEL,
        start_date="",
        end_date="",
        read_lookback=FACTOR_PERIODS + 1,
        label_tail=20,
        observation_time="close",
        decision_time="next_open",
        label_price="close",
        objective_horizon=10,
    )

    return graph, definition


FACTOR_FACTORY = build_factor
