"""Tests for factor combination module."""

from __future__ import annotations

import json
from dataclasses import replace

import numpy as np
import pytest

from factor_runtime.combination import (
    analyze_factor_correlation,
    combine_factors_weighted,
    optimize_factor_weights,
    orthogonalize_factors,
)
from factor_runtime.contracts import FactorDefinition, FactorEvaluationSpec, FactorMetrics, FactorRunResult
from quant_runtime.contracts import RunContract, UniverseEvidence
from quant_runtime.stores import FeatureRef

pytestmark = pytest.mark.unit


def _make_factor_result(
    name: str, mean_ic: float, ic_ir: float, daily_ics: list[float], horizon: int = 1
) -> FactorRunResult:
    """Create a mock FactorRunResult for testing."""
    factor_def = FactorDefinition(
        name=name,
        primary=FeatureRef(name=f"feat_{name}", node_id=f"node_{name}", dtype="float32"),
        evaluation=FactorEvaluationSpec(horizons=(horizon,)),
    )

    metrics = (
        FactorMetrics(
            horizon=horizon,
            mean_ic=mean_ic,
            mean_rank_ic=mean_ic * 0.95,
            ic_ir=ic_ir,
            rank_ic_ir=ic_ir * 0.95,
            mean_long_short=0.02,
            valid_dates=len(daily_ics),
            total_dates=len(daily_ics),
            coverage=1.0,
            positive_ic_ratio=0.55,
        ),
    )

    daily_records = tuple(
        {
            "trade_date": f"2024-01-{i + 1:02d}",
            "horizon": horizon,
            "ic": ic,
            "rank_ic": ic * 0.95,
            "long_short_return": 0.02,
            "breadth": 100,
        }
        for i, ic in enumerate(daily_ics)
    )

    run_contract = RunContract(
        dataset_id="test_dataset", start_date="2024-01-01", end_date="2024-01-31", universe=UniverseEvidence()
    )

    return FactorRunResult(
        run_contract=run_contract,
        factor_definition=factor_def,
        metrics=metrics,
        daily_records=daily_records,
        layer_records=(),
        causality={},
        exposure_report={},
        classification="Passed",
    )


def test_combine_factors_weighted_equal_weights() -> None:
    """Test factor combination with equal weights."""
    results = [
        _make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", 0.03, 1.2, [0.02, 0.03, 0.04]),
    ]

    combined = combine_factors_weighted(results)

    assert combined["name"] == "combined_factor"
    assert "factor_a" in combined["weights"]
    assert "factor_b" in combined["weights"]
    assert abs(combined["weights"]["factor_a"] - 0.5) < 1e-6
    assert abs(combined["weights"]["factor_b"] - 0.5) < 1e-6


def test_combine_factors_weighted_custom_weights() -> None:
    """Test factor combination with custom weights."""
    results = [
        _make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", 0.03, 1.2, [0.02, 0.03, 0.04]),
    ]

    combined = combine_factors_weighted(results, weights=[0.7, 0.3])

    assert abs(combined["weights"]["factor_a"] - 0.7) < 1e-6
    assert abs(combined["weights"]["factor_b"] - 0.3) < 1e-6


def test_combine_factors_weighted_normalizes_weights() -> None:
    """Test that weights are normalized to sum to 1."""
    results = [
        _make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", 0.03, 1.2, [0.02, 0.03, 0.04]),
    ]

    combined = combine_factors_weighted(results, weights=[2.0, 3.0])

    assert abs(combined["weights"]["factor_a"] - 0.4) < 1e-6
    assert abs(combined["weights"]["factor_b"] - 0.6) < 1e-6


def test_combine_factors_weighted_requires_multiple_factors() -> None:
    """Test that at least 2 factors are required."""
    results = [_make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06])]

    with pytest.raises(ValueError, match="at least 2 factors"):
        combine_factors_weighted(results)


def test_combine_factors_weighted_validates_weight_count() -> None:
    """Test that weight count must match factor count."""
    results = [
        _make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", 0.03, 1.2, [0.02, 0.03, 0.04]),
    ]

    with pytest.raises(ValueError, match="Number of weights"):
        combine_factors_weighted(results, weights=[0.5])


def test_orthogonalize_factors_gram_schmidt() -> None:
    """Test Gram-Schmidt orthogonalization."""
    results = [
        _make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", 0.03, 1.2, [0.02, 0.03, 0.04]),
    ]

    result = orthogonalize_factors(results, method="gram_schmidt")

    assert result["method"] == "gram_schmidt"
    assert "factor_a" in result["factors"]
    assert "factor_b" in result["factors"]


def test_orthogonalize_factors_pca() -> None:
    """Test PCA orthogonalization."""
    results = [
        _make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", 0.03, 1.2, [0.02, 0.03, 0.04]),
    ]

    result = orthogonalize_factors(results, method="pca")

    assert result["method"] == "pca"
    assert len(result["factors"]) == 2


def test_orthogonalize_factors_requires_multiple_factors() -> None:
    """Test that at least 2 factors are required."""
    results = [_make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06])]

    with pytest.raises(ValueError, match="at least 2 factors"):
        orthogonalize_factors(results)


def test_optimize_factor_weights_equal() -> None:
    """Test equal weight optimization."""
    results = [
        _make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", 0.03, 1.2, [0.02, 0.03, 0.04]),
    ]

    weights = optimize_factor_weights(results, horizon=1, method="equal")

    assert abs(weights["factor_a"] - 0.5) < 1e-6
    assert abs(weights["factor_b"] - 0.5) < 1e-6


def test_optimize_factor_weights_ic_weighted() -> None:
    """Test IC-weighted optimization."""
    results = [
        _make_factor_result("factor_a", 0.06, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", 0.03, 1.2, [0.02, 0.03, 0.04]),
    ]

    weights = optimize_factor_weights(results, horizon=1, method="ic_weighted")

    assert weights["factor_a"] > weights["factor_b"]
    assert abs(sum(weights.values()) - 1.0) < 1e-6


def test_optimize_factor_weights_ir_weighted() -> None:
    """Test IR-weighted optimization."""
    results = [
        _make_factor_result("factor_a", 0.05, 2.0, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", 0.03, 1.0, [0.02, 0.03, 0.04]),
    ]

    weights = optimize_factor_weights(results, horizon=1, method="ir_weighted")

    assert weights["factor_a"] > weights["factor_b"]
    assert abs(sum(weights.values()) - 1.0) < 1e-6


def test_optimize_factor_weights_handles_negative_ic() -> None:
    """Test that negative ICs are treated as zero weight."""
    results = [
        _make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", -0.02, 1.2, [0.02, 0.03, 0.04]),
    ]

    weights = optimize_factor_weights(results, horizon=1, method="ic_weighted")

    assert weights["factor_a"] == 1.0
    assert weights["factor_b"] == 0.0


def test_optimize_factor_weights_fallback_to_equal() -> None:
    """Test fallback to equal weights when all ICs are non-positive."""
    results = [
        _make_factor_result("factor_a", -0.01, 1.5, [0.04, 0.05, 0.06]),
        _make_factor_result("factor_b", -0.02, 1.2, [0.02, 0.03, 0.04]),
    ]

    weights = optimize_factor_weights(results, horizon=1, method="ic_weighted")

    assert abs(weights["factor_a"] - 0.5) < 1e-6
    assert abs(weights["factor_b"] - 0.5) < 1e-6


def test_analyze_factor_correlation_basic() -> None:
    """Test basic factor correlation analysis."""
    daily_ics_a = [0.04, 0.05, 0.06, 0.05, 0.04]
    daily_ics_b = [0.04, 0.05, 0.06, 0.05, 0.04]

    results = [
        _make_factor_result("factor_a", 0.05, 1.5, daily_ics_a),
        _make_factor_result("factor_b", 0.05, 1.5, daily_ics_b),
    ]

    analysis = analyze_factor_correlation(results, horizon=1, threshold=0.7)

    assert analysis["horizon"] == 1
    assert analysis["num_factors"] == 2
    assert "correlation_matrix" in analysis
    assert "redundant_pairs" in analysis
    assert "recommendations" in analysis
    assert "summary" in analysis


def test_analyze_factor_correlation_high_correlation() -> None:
    """Test detection of highly correlated factors."""
    daily_ics_a = [0.04, 0.05, 0.06, 0.05, 0.04]
    daily_ics_b = [0.041, 0.051, 0.061, 0.051, 0.041]

    results = [
        _make_factor_result("factor_a", 0.05, 1.5, daily_ics_a),
        _make_factor_result("factor_b", 0.05, 1.5, daily_ics_b),
    ]

    analysis = analyze_factor_correlation(results, horizon=1, threshold=0.9)

    assert len(analysis["redundant_pairs"]) > 0
    assert analysis["redundant_pairs"][0]["correlation"] > 0.9


def test_analyze_factor_correlation_low_correlation() -> None:
    """Test with uncorrelated factors."""
    daily_ics_a = [0.04, 0.05, 0.06, 0.05, 0.04]
    daily_ics_b = [0.01, -0.01, 0.02, -0.02, 0.01]

    results = [
        _make_factor_result("factor_a", 0.05, 1.5, daily_ics_a),
        _make_factor_result("factor_b", 0.01, 1.0, daily_ics_b),
    ]

    analysis = analyze_factor_correlation(results, horizon=1, threshold=0.7)

    assert len(analysis["redundant_pairs"]) == 0


def test_analyze_factor_correlation_requires_multiple_factors() -> None:
    """Test that at least 2 factors are required."""
    results = [_make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06])]

    with pytest.raises(ValueError, match="at least 2 factors"):
        analyze_factor_correlation(results, horizon=1)


def test_analyze_factor_correlation_insufficient_data() -> None:
    """Test handling of factors with no data at specified horizon."""
    results = [
        _make_factor_result("factor_a", 0.05, 1.5, [0.04, 0.05, 0.06], horizon=1),
        _make_factor_result("factor_b", 0.03, 1.2, [0.02, 0.03, 0.04], horizon=1),
    ]

    analysis = analyze_factor_correlation(results, horizon=5)

    assert "error" in analysis
    assert "Insufficient factors" in analysis["error"]


def _with_values(result: FactorRunResult, values: list[float]) -> FactorRunResult:
    return replace(
        result,
        factor_records=tuple(
            {"trade_date": f"2024-01-{index // 4 + 1:02d}", "stock_code": f"S{index % 4}", "value": value}
            for index, value in enumerate(values)
        ),
    )


@pytest.mark.parametrize("method", ["gram_schmidt", "pca"])
def test_orthogonalization_is_per_date_and_cannot_rewrite_history(method: str) -> None:
    first = _with_values(_make_factor_result("a", 0.1, 0.5, [0.1, 0.2]), [1.0, 2.0, 4.0, 7.0])
    second = _with_values(_make_factor_result("b", 0.1, 0.5, [0.2, 0.3]), [2.0, 5.0, 1.0, 3.0])
    history = orthogonalize_factors([first, second], method=method)
    extended = orthogonalize_factors(
        [
            _with_values(first, [1.0, 2.0, 4.0, 7.0, 1000.0, -50.0, 80.0, 20.0]),
            _with_values(second, [2.0, 5.0, 1.0, 3.0, -90.0, 300.0, 200.0, -1.0]),
        ],
        method=method,
    )
    assert extended["fit_scope"] == "per_trade_date"
    assert extended["records"][:4] == history["records"]
    columns = history["component_names"]
    matrix = np.array([[row[name] for name in columns] for row in history["records"]])
    assert abs(float(np.dot(matrix[:, 0], matrix[:, 1]))) < 1e-12
    shuffled = orthogonalize_factors(
        [replace(first, factor_records=tuple(reversed(first.factor_records))), second], method=method
    )
    assert shuffled["records"] == history["records"]


def test_gram_schmidt_emits_zero_for_collinear_factor() -> None:
    first = _with_values(_make_factor_result("a", 0.1, 0.5, [0.1]), [1.0, 2.0, 4.0, 7.0])
    second = _with_values(_make_factor_result("b", 0.1, 0.5, [0.1]), [3.0, 5.0, 9.0, 15.0])
    result = orthogonalize_factors([first, second])
    assert [row["b"] for row in result["records"]] == [0.0, 0.0, 0.0, 0.0]


def test_combination_aligns_finite_unique_keys_and_sorts_output() -> None:
    first = _with_values(_make_factor_result("a", 0.1, 0.5, [0.1]), [1.0, np.inf, 4.0, 7.0])
    second = _with_values(_make_factor_result("b", 0.1, 0.5, [0.1]), [2.0, 5.0, 1.0, 3.0])
    combined = combine_factors_weighted(
        [replace(first, factor_records=tuple(reversed(first.factor_records))), second], weights=[2.0, 3.0]
    )
    assert [row["stock_code"] for row in combined["records"]] == ["S0", "S2", "S3"]
    np.testing.assert_allclose([row["value"] for row in combined["records"]], [1.6, 2.2, 4.6])
    json.dumps(combined, allow_nan=False)


@pytest.mark.parametrize(
    "operation",
    [combine_factors_weighted, orthogonalize_factors, lambda values: analyze_factor_correlation(values, horizon=1)],
)
def test_factor_transforms_reject_duplicate_stock_date_keys(operation) -> None:
    first = _with_values(_make_factor_result("a", 0.1, 0.5, [0.1]), [1.0, 2.0, 4.0, 7.0])
    second = _with_values(_make_factor_result("b", 0.1, 0.5, [0.1]), [2.0, 5.0, 1.0, 3.0])
    first = replace(first, factor_records=(*first.factor_records, first.factor_records[0]))
    with pytest.raises(ValueError, match="duplicate stock-date"):
        operation([first, second])


def test_correlation_uses_one_basis_for_mixed_legacy_and_value_results() -> None:
    first = _with_values(_make_factor_result("a", 0.1, 0.5, [0.1, 0.2, 0.3]), [4.0, 1.0, 2.0, 8.0])
    second = _make_factor_result("b", 0.1, 0.5, [0.2, 0.4, 0.6])
    analysis = analyze_factor_correlation([first, second], horizon=1)
    assert analysis["correlation_basis"] == "daily_rank_ic"
    assert analysis["correlation_matrix"]["a"]["b"] == pytest.approx(1.0)


def test_correlation_with_constant_values_has_json_null_diagnostics() -> None:
    first = _with_values(_make_factor_result("a", 0.1, 0.5, [0.1]), [1.0, 1.0, 1.0, 1.0])
    second = _with_values(_make_factor_result("b", 0.1, 0.5, [0.1]), [2.0, 5.0, 1.0, 3.0])
    analysis = analyze_factor_correlation([first, second], horizon=1)
    assert analysis["summary"]["mean_abs_correlation"] is None
    assert analysis["correlation_matrix"]["a"]["b"] is None
    json.dumps(analysis, allow_nan=False)


def test_optimization_rejects_duplicate_names_and_ignores_nonfinite_metrics() -> None:
    first = _make_factor_result("a", 0.1, 0.5, [0.1])
    with pytest.raises(ValueError, match="unique"):
        optimize_factor_weights([first, first], horizon=1)
    second = _make_factor_result("b", np.inf, np.inf, [0.1])
    assert optimize_factor_weights([first, second], horizon=1, method="ic_weighted") == {"a": 1.0, "b": 0.0}
