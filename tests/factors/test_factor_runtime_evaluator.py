from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from factor_runtime import (
    FactorDefinition,
    FactorEvaluationSpec,
    FactorEvaluator,
    FactorMetrics,
    QualificationObjective,
)
from factor_runtime.evaluator import build_horizon_decay, build_layer_analysis
from factor_runtime.input import base_column_values, label_price_columns
from quant_runtime.contracts import RunContract, UniverseEvidence
from quant_runtime.exceptions import ContractError, EvaluationError
from quant_runtime.labels import LabelCompiler, LabelGraph, TradingCalendar
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef, FeatureRef, FeatureStore, LabelRef, LabelStore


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
    labels = (
        LabelCompiler()
        .compile(label_graph)
        .execute(base, row_space=row_space, calendar=TradingCalendar.from_values(dates))
    )
    feature_store = FeatureStore(row_space)
    factor_ref = FeatureRef("factor_value", node_id="factor_value")
    factor_values = np.repeat(np.asarray([3.0, 2.0, 1.0]), 4)
    feature_store.register(factor_ref, factor_values)
    feature_store.seal()
    contract = RunContract(
        dataset_id="synthetic", horizons=(1,), quantiles=3, minimum_breadth=3, universe=UniverseEvidence()
    )
    definition = FactorDefinition(
        name="synthetic_perfect",
        primary=factor_ref,
        evaluation=FactorEvaluationSpec(horizons=(1,), quantiles=3, minimum_breadth=3),
    )
    return row_space, feature_store, labels, (label_ref, contract, definition)


def test_factor_labels_start_at_executable_price_and_keep_adjustments_consistent() -> None:
    dates = pd.bdate_range("2025-01-06", periods=4)
    panel = pd.DataFrame(
        {
            "stock_code": ["A"] * 4,
            "trade_date": dates,
            "open": [10.0, 8.0, 4.0, 4.5],
            "close": [10.0, 8.0, 4.5, 5.0],
            "adj_factor": [1.0, 1.0, 2.0, 2.0],
            "industry": ["材料"] * 4,
        }
    )
    adjusted, entry, exit_, basis = label_price_columns(panel, entry_price="open", label_price="close")
    assert basis == "hfq" and adjusted["close"].equals(panel["close"])
    rows = RowSpace.from_frame(adjusted, trading_dates=dates)
    base = BaseColumnStore(rows)
    for name in (entry, exit_):
        base.register(BaseRef(name), base_column_values(adjusted[name], dtype="float64"))
    industry = BaseRef("industry", dtype="object")
    base.register(industry, base_column_values(adjusted["industry"], dtype=industry.dtype))
    base.seal()
    graph = LabelGraph()
    same_session = graph.add_forward_return(BaseRef(entry), BaseRef(exit_), horizon=1, entry_offset=1, target_offset=1)
    next_session = graph.add_forward_return(BaseRef(entry), BaseRef(exit_), horizon=2, entry_offset=1, target_offset=2)
    labels = LabelCompiler().compile(graph).execute(base, row_space=rows, calendar=TradingCalendar.from_values(dates))
    assert labels.get(same_session)[0] == pytest.approx(0.0)
    assert labels.get(next_session)[0] == pytest.approx(9 / 8 - 1)
    assert np.isnan(labels.get(same_session)[-1])
    assert base.get(industry).tolist() == ["材料"] * 4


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
    assert result.layer_analysis["schema_version"] == "factor-layer-analysis-v1"
    assert result.layer_analysis["horizons"][0]["complete_quantile_dates"] == 3
    assert result.horizon_decay["summary"]["reference_horizon"] == 1
    assert result.evidence.evidence_tier == "static_universe"


def test_factor_evaluation_reuses_the_same_row_space_without_rebuilding_identity(monkeypatch) -> None:
    row_space, features, labels, metadata = _fixture()
    label_ref, contract, definition = metadata
    monkeypatch.setattr(RowSpace, "identity", lambda self: pytest.fail("identical row space was rehashed"))
    result = FactorEvaluator().evaluate(
        definition=definition,
        feature_store=features,
        label_store=labels,
        row_space=row_space,
        label_refs_by_horizon={1: label_ref},
        run_contract=contract,
    )
    assert result.metrics[0].mean_rank_ic == 1.0


@pytest.mark.parametrize("changed", ["eligibility", "availability", "calendar"])
def test_factor_evaluation_rejects_equal_keys_with_different_row_policies(changed) -> None:
    row_space, features, labels, metadata = _fixture()
    label_ref, contract, definition = metadata
    if changed == "eligibility":
        alternate = replace(row_space, eligibility_mask=np.zeros(row_space.n_rows, dtype=bool))
    elif changed == "availability":
        alternate = replace(row_space, availability_masks={"close": np.zeros(row_space.n_rows, dtype=bool)})
    else:
        alternate = replace(row_space, calendar_dates=(*row_space.calendar_dates, "2024-01-05"))
    different_features = FeatureStore(alternate)
    different_features.register(definition.primary, features.get(definition.primary))
    different_features.seal()
    with pytest.raises(ContractError, match="feature store and RowSpace"):
        FactorEvaluator().evaluate(
            definition=definition,
            feature_store=different_features,
            label_store=labels,
            row_space=row_space,
            label_refs_by_horizon={1: label_ref},
            run_contract=contract,
        )


def test_layer_analysis_separates_partial_dates_and_membership_turnover() -> None:
    records = [
        {"trade_date": "2024-01-01", "horizon": 1, "layer": 1, "count": 2, "equal_weight_return": 0.1},
        {"trade_date": "2024-01-01", "horizon": 1, "layer": 2, "count": 2, "equal_weight_return": 0.0},
        {
            "trade_date": "2024-01-02",
            "horizon": 1,
            "layer": 1,
            "count": 2,
            "equal_weight_return": 0.2,
            "membership_turnover": 0.5,
        },
        {
            "trade_date": "2024-01-02",
            "horizon": 1,
            "layer": 2,
            "count": 2,
            "equal_weight_return": -0.1,
            "membership_turnover": 0.0,
        },
        {
            "trade_date": "2024-01-03",
            "horizon": 1,
            "layer": 1,
            "count": 2,
            "equal_weight_return": 0.3,
            "membership_turnover": 0.5,
        },
        {"trade_date": "2024-01-03", "horizon": 1, "layer": 2, "count": 0, "equal_weight_return": None},
    ]
    analysis = build_layer_analysis(records)
    horizon = analysis["horizons"][0]
    assert horizon["complete_quantile_dates"] == 2
    assert horizon["partial_quantile_dates"] == 1
    assert horizon["monotonicity"]["mean_high_to_low_spearman"] == pytest.approx(1.0)
    assert horizon["long_short"]["mean_forward_return"] == pytest.approx(0.2)
    first_layer = horizon["layers"][0]
    assert first_layer["mean_forward_return"] == pytest.approx(0.2)
    assert first_layer["mean_membership_turnover"] == pytest.approx(0.5)
    assert first_layer["compounded_forward_label_return"] == pytest.approx((1.1 * 1.2 * 1.3) - 1)
    with pytest.raises(ValueError, match="duplicate layer"):
        build_layer_analysis([*records, records[0]])


def test_horizon_decay_projects_retention_trend_and_layer_monotonicity() -> None:
    metrics = (
        FactorMetrics(1, 0.1, 0.1, 1.0, 1.0, 0.02, 10, 10, 1.0, 0.6),
        FactorMetrics(5, 0.06, 0.06, 0.8, 0.8, 0.01, 10, 10, 1.0, 0.6),
        FactorMetrics(10, 0.04, 0.04, 0.6, 0.6, 0.005, 10, 10, 1.0, 0.5),
    )
    layer_analysis = {
        "horizons": [
            {"horizon": 1, "monotonicity": {"mean_high_to_low_spearman": 0.8}},
            {"horizon": 5, "monotonicity": {"mean_high_to_low_spearman": 0.5}},
            {"horizon": 10, "monotonicity": {"mean_high_to_low_spearman": 0.2}},
        ]
    }
    decay = build_horizon_decay(metrics, layer_analysis)
    assert decay["metrics"] == [metric.to_dict() for metric in metrics]
    assert decay["horizons"][1]["rank_ic_retention"] == pytest.approx(0.6)
    assert decay["horizons"][2]["rank_ic_retention"] == pytest.approx(0.4)
    assert decay["horizons"][1]["mean_high_to_low_spearman"] == pytest.approx(0.5)
    assert decay["summary"]["rank_ic_trend"] == "decaying"
    assert 5 < decay["summary"]["estimated_half_retention_horizon"] < 10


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
        causality={"status": "passed"},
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

    unverified = FactorEvaluator().evaluate(
        definition=definition,
        feature_store=features,
        label_store=labels,
        row_space=row_space,
        label_refs_by_horizon={1: label_ref},
        run_contract=contract,
        objective=QualificationObjective(horizon=1, min_mean_rank_ic=0.9),
    )
    assert unverified.classification == "Invalid"
    assert unverified.invalid_reasons == ("causality_not_verified",)


def test_evaluator_percentile_rank_preserves_actual_percentiles() -> None:
    row_space, features, labels, metadata = _fixture()
    label_ref, contract, definition = metadata
    definition = replace(definition, preprocessing=("pct_rank",))
    result = FactorEvaluator().evaluate(
        definition=definition,
        feature_store=features,
        label_store=labels,
        row_space=row_space,
        label_refs_by_horizon={1: label_ref},
        run_contract=contract,
    )
    first_day = {
        record["stock_code"]: record["value"]
        for record in result.factor_records
        if record["trade_date"] == "2024-01-01"
    }
    assert first_day == {"A": 1.0, "B": 2 / 3, "C": 1 / 3}


@pytest.mark.parametrize("unsealed_store", ["feature", "label"])
def test_evaluator_requires_sealed_stores(unsealed_store: str) -> None:
    row_space, features, labels, metadata = _fixture()
    label_ref, contract, definition = metadata
    if unsealed_store == "feature":
        features = FeatureStore(row_space, [(definition.primary, features.get(definition.primary))])
    else:
        labels = LabelStore(row_space, [(label_ref, labels.get(label_ref))])
    with pytest.raises(ContractError, match="sealed"):
        FactorEvaluator().evaluate(
            definition=definition,
            feature_store=features,
            label_store=labels,
            row_space=row_space,
            label_refs_by_horizon={1: label_ref},
            run_contract=contract,
        )


def _neutralization_fixture():
    panel = pd.DataFrame({"stock_code": [f"S{i}" for i in range(8)], "trade_date": ["2024-01-01"] * 8})
    rows = RowSpace.from_frame(panel)
    primary, exposure, weight, group = [FeatureRef(name) for name in ("factor", "size", "weight", "industry")]
    values = np.array([1.0, 2.0, 5.0, 4.0, 3.0, 8.0, 6.0, 10.0])
    exposures = np.array([1.0, 2.0, 3.0, 4.0, 1.0, 2.0, 3.0, 4.0])
    weights = np.array([1.0, 2.0, 1.0, 3.0, 2.0, 1.0, 3.0, 1.0])
    groups = np.array([1.0] * 4 + [2.0] * 4)
    features = FeatureStore(rows, [(primary, values), (exposure, exposures), (weight, weights), (group, groups)])
    features.seal()
    label = LabelRef("future")
    labels = LabelStore(rows, [(label, np.arange(8.0))])
    labels.seal()
    definition = FactorDefinition(
        name="neutralized",
        primary=primary,
        exposure_refs=(exposure, weight, group),
        neutralization={"weight_ref": "weight", "group_ref": "industry", "min_samples": 3},
    )
    return rows, features, labels, label, definition, values, exposures, weights


def test_evaluator_executes_grouped_weighted_neutralization_from_declared_refs() -> None:
    rows, features, labels, label, definition, values, exposures, weights = _neutralization_fixture()
    result = FactorEvaluator().evaluate(
        definition=definition,
        feature_store=features,
        label_store=labels,
        row_space=rows,
        label_refs_by_horizon={1: label},
        run_contract=RunContract(dataset_id="neutralization"),
    )
    expected = np.empty(8)
    for indexes in (np.arange(4), np.arange(4, 8)):
        design = np.column_stack((np.ones(4), exposures[indexes]))
        sqrt_weights = np.sqrt(weights[indexes])
        beta = np.linalg.lstsq(design * sqrt_weights[:, None], values[indexes] * sqrt_weights, rcond=None)[0]
        expected[indexes] = values[indexes] - design @ beta
    np.testing.assert_allclose([row["value"] for row in result.factor_records], expected)
    assert result.exposure_report["status"] == "applied"
    assert result.exposure_report["method"] == "grouped_weighted_cross_sectional_ols"
    assert result.exposure_report["weight_ref"] == "weight"
    assert result.exposure_report["group_ref"] == "industry"
    assert result.exposure_report["daily"][0]["trade_date"] == "2024-01-01"
    summary = result.exposure_report["summary"]
    assert summary["fitted_dates"] == 1
    assert summary["mean_r_squared"] is not None
    exposure = result.exposure_report["exposures"][0]
    assert exposure["name"] == "size"
    assert exposure["mean_abs_correlation_reduction"] is not None
    assert result.causality["feature_store_sealed"] is True
    assert "feature_phase_sealed_before_label_phase" not in result.causality


@pytest.mark.parametrize(
    "settings, message",
    [
        ({"unknown": 1}, "unsupported neutralization"),
        ({"weight_ref": "undeclared"}, "declared exposure_ref"),
        ({"group_ref": "factor"}, "declared exposure_ref"),
        ({"min_samples": 1.5}, "positive integer"),
    ],
)
def test_evaluator_rejects_ignored_or_undeclared_neutralization_options(settings, message: str) -> None:
    rows, features, labels, label, definition, *_ = _neutralization_fixture()
    with pytest.raises(EvaluationError, match=message):
        FactorEvaluator().evaluate(
            definition=replace(definition, neutralization=settings),
            feature_store=features,
            label_store=labels,
            row_space=rows,
            label_refs_by_horizon={1: label},
            run_contract=RunContract(dataset_id="neutralization"),
        )


def test_rsi_template_matches_rolling_reference_and_preserves_warmup(monkeypatch) -> None:
    from factor_library.templates import rsi_template
    from quant_runtime.planning import FeatureCompiler

    monkeypatch.setattr(rsi_template, "FACTOR_PERIODS", 3)
    prices = {
        "DOWN": [20.0, 19.0, 18.0, 17.0, 16.0, 15.0, 14.0, 13.0],
        "FLAT": [10.0] * 8,
        "GAP": [10.0, 11.0, 12.0, np.nan, 14.0, 15.0, 16.0, 17.0],
        "MIXED": [10.0, 12.0, 11.0, 15.0, 13.0, 14.0, 18.0, 17.0],
        "UP": [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0],
    }
    dates = pd.date_range("2024-01-01", periods=8)
    panel = pd.DataFrame(
        [
            {"stock_code": code, "trade_date": date, "close": price}
            for code, values in sorted(prices.items())
            for date, price in zip(dates, values)
        ]
    )
    rows = RowSpace.from_frame(panel)
    base = BaseColumnStore(rows, [(BaseRef("close"), panel["close"].to_numpy())])
    base.seal()
    graph, definition = rsi_template.build_factor()
    result = FeatureCompiler().compile(graph).execute(base).get(definition.primary)
    for index, (code, values) in enumerate(sorted(prices.items())):
        delta = pd.Series(values, index=dates).sort_index().diff()
        gains = delta.clip(lower=0).rolling(3, min_periods=3).mean()
        losses = (-delta.clip(upper=0)).rolling(3, min_periods=3).mean()
        expected = 100 * gains / (gains + losses)
        expected = expected.mask((gains + losses).eq(0), 50.0)
        np.testing.assert_allclose(result[index * 8 : (index + 1) * 8], expected, equal_nan=True, err_msg=code)
    assert result[3] == 0.0
    assert result[8 + 3] == 50.0
    assert result[4 * 8 + 3] == 100.0
    assert definition.read_lookback == 4
