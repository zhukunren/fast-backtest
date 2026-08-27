"""Small token-free factor module used by the candidate authoring tests."""
from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef


def build_factor():
    graph = FeatureGraph()
    close = BaseRef("close")
    factor = graph.add(
        "pct_change",
        (close,),
        output_name="factor_value",
        params={"periods": 1},
        lookback=1,
    )
    return graph, FactorDefinition(
        name="fixture_factor",
        primary=factor,
        evaluation=FactorEvaluationSpec(horizons=(1,), quantiles=2, minimum_breadth=2),
    )


FACTOR_FACTORY = build_factor
