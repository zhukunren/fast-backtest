"""M5: five-trading-day close momentum for ChiNext and STAR stocks."""
from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef


FACTOR_NAME = "m5"
UNIVERSE_MODE = "static_snapshot"
UNIVERSE_PREFIXES = ("300", "301", "688")
UNIVERSE_LABEL = "创业板 + 科创板"


def build_factor():
    graph = FeatureGraph()
    close = BaseRef("close")
    m5 = graph.add(
        "pct_change",
        (close,),
        output_name="m5",
        node_id="m5",
        params={"periods": 5},
        lookback=5,
        warmup=5,
        scope="stock",
    )
    definition = FactorDefinition(
        name=FACTOR_NAME,
        primary=m5,
        direction=1,
        universe_prefixes=UNIVERSE_PREFIXES,
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10, 20),
            quantiles=5,
            minimum_breadth=5,
        ),
        family="momentum",
        title="M5 五日动量",
        hypothesis="过去 5 个交易日收盘收益为正且更高的创业板/科创板股票，作为横截面动量候选。",
        source_version="m5-v1",
        feature="close.pct_change(5)",
        universe_mode=UNIVERSE_MODE,
        universe_label=UNIVERSE_LABEL,
        start_date="",
        end_date="",
        read_lookback=5,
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
