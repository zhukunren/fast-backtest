from __future__ import annotations

import numpy as np
import pandas as pd

from factor_runtime import FactorDefinition, FactorEvaluationSpec, FactorEvaluator, QualificationObjective
from quant_runtime.contracts import RunContract, UniverseEvidence
from quant_runtime.labels import LabelCompiler, LabelGraph, TradingCalendar
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef, FeatureRef, FeatureStore


def _fixture() -> tuple[RowSpace, FeatureStore, object, object]:
    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    growth = {"A": 1.3, "B": 1.2, "C": 1.1}
    rows = []
    for code, multiplier in growth.items():
        for index, date in enumerate(dates):
            rows.append({"stock_code": code, "trade_date": date, "close": multiplier**index})
    panel = pd.DataFrame(rows)
    row_space = RowSpace.from_frame(panel, trading_dates=dates).with_horizons((1,))
    canonical = panel.sort_values(["stock_code", "trade_date"], kind="mergesort")
    base = BaseColumnStore(row_space)
    close = BaseRef("close")
    base.register(close, canonical["close"].to_numpy())
    base.seal()
    label_graph = LabelGraph()
    label_ref = label_graph.add_forward_return(close, horizon=1, output_name="forward_1")
    labels = LabelCompiler().compile(label_graph).execute(
        base,
        row_space=row_space,
        calendar=TradingCalendar.from_values(dates),
    )
    feature_store = FeatureStore(row_space)
    factor_ref = FeatureRef("factor_value", node_id="factor_value")
    factor_values = np.repeat(np.asarray([3.0, 2.0, 1.0]), 4)
    feature_store.register(factor_ref, factor_values)
    feature_store.seal()
    contract = RunContract(
        dataset_id="synthetic",
        horizons=(1,),
        quantiles=3,
        minimum_breadth=3,
        universe=UniverseEvidence(),
    )
    definition = FactorDefinition(
        name="synthetic_perfect",
        primary=factor_ref,
        evaluation=FactorEvaluationSpec(horizons=(1,), quantiles=3, minimum_breadth=3),
    )
    return row_space, feature_store, labels, (label_ref, contract, definition)


def test_factor_evaluator_matches_perfect_positive_rank_signal_and_layers() -> None:
    row_space, features, labels, metadata = _fixture()
    label_ref, contract, definition = metadata
    result = FactorEvaluator().evaluate(
        definition=definition,
        feature_store=features,
        label_store=labels,
        row_space=row_space,
        label_refs_by_horizon={1: label_ref},
        run_contract=contract,
    )
    metric = result.metrics[0]
    assert result.classification == "Diagnostic"
    assert metric.mean_rank_ic == 1.0
    assert metric.coverage == 0.75
    assert metric.mean_long_short is not None and metric.mean_long_short > 0
    assert [record["count"] for record in result.daily_records] == [3, 3, 3, 0]
    assert result.factor_records
    assert result.layer_records[0]["quantile"] == result.layer_records[0]["layer"]
    assert result.layer_records[0]["forward_return"] == result.layer_records[0]["equal_weight_return"]
    assert result.evidence.evidence_tier == "static_universe"


def test_factor_objective_produces_passed_and_unmet_without_changing_evaluation() -> None:
    row_space, features, labels, metadata = _fixture()
    label_ref, contract, definition = metadata
    passed = FactorEvaluator().evaluate(
        definition=definition,
        feature_store=features,
        label_store=labels,
        row_space=row_space,
        label_refs_by_horizon={1: label_ref},
        run_contract=contract,
        objective=QualificationObjective(horizon=1, min_mean_rank_ic=0.9),
    )
    unmet = FactorEvaluator().evaluate(
        definition=definition,
        feature_store=features,
        label_store=labels,
        row_space=row_space,
        label_refs_by_horizon={1: label_ref},
        run_contract=contract,
        objective=QualificationObjective(horizon=1, min_mean_rank_ic=1.1),
    )
    assert passed.classification == "Passed"
    assert unmet.classification == "Unmet"
    assert unmet.invalid_reasons
