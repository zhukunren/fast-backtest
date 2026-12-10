"""Tests for factor research workflow automation."""

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from factor_runtime.contracts import FactorDefinition, FactorEvaluationSpec, FactorMetrics, FactorRunResult
from factor_runtime.workflow import (
    FactorComparison,
    calculate_rolling_ic_stats,
    compare_factor_metrics,
    extract_daily_ic_series,
    filter_qualified_factors,
    generate_research_report,
    rank_factors_by_metric,
)
from quant_runtime.contracts import RunContract
from quant_runtime.stores import FeatureRef


@pytest.fixture
def sample_metrics():
    """Create sample factor metrics for testing."""
    return [
        FactorMetrics(
            horizon=1,
            mean_ic=0.03,
            mean_rank_ic=0.04,
            ic_ir=0.8,
            rank_ic_ir=1.0,
            mean_long_short=0.002,
            valid_dates=100,
            total_dates=120,
            coverage=0.833,
            positive_ic_ratio=0.58,
        ),
        FactorMetrics(
            horizon=5,
            mean_ic=0.05,
            mean_rank_ic=0.06,
            ic_ir=1.2,
            rank_ic_ir=1.5,
            mean_long_short=0.008,
            valid_dates=100,
            total_dates=120,
            coverage=0.833,
            positive_ic_ratio=0.62,
        ),
    ]


@pytest.fixture
def sample_factor_result(sample_metrics):
    """Create a sample factor result for testing."""
    run_contract = RunContract(
        dataset_id="test_panel",
        start_date="2024-01-01",
        end_date="2024-12-31",
        horizons=(1, 5),
        quantiles=5,
        minimum_breadth=5,
        factor_direction=1,
    )

    definition = FactorDefinition(
        name="test_momentum",
        primary=FeatureRef(name="momentum", node_id="m20", dtype="float64"),
        direction=1,
        evaluation=FactorEvaluationSpec(horizons=(1, 5), quantiles=5, minimum_breadth=5),
        family="momentum",
        title="Test Momentum",
        hypothesis="Test hypothesis",
    )

    return FactorRunResult(
        run_contract=run_contract,
        factor_definition=definition,
        metrics=tuple(sample_metrics),
        daily_records=tuple(
            [
                {"trade_date": "2024-01-02", "horizon": 1, "ic": 0.05, "rank_ic": 0.06},
                {"trade_date": "2024-01-03", "horizon": 1, "ic": 0.03, "rank_ic": 0.04},
                {"trade_date": "2024-01-04", "horizon": 1, "ic": 0.02, "rank_ic": 0.03},
            ]
        ),
        layer_records=tuple(),
        causality={"status": "passed"},
        exposure_report={"status": "not_requested"},
        classification="Passed",
    )


def test_compare_factor_metrics(sample_factor_result, sample_metrics):
    """Test factor metrics comparison."""
    # Create a second result with different metrics
    metrics_b = [
        FactorMetrics(
            horizon=1,
            mean_ic=0.025,
            mean_rank_ic=0.035,
            ic_ir=0.7,
            rank_ic_ir=0.9,
            mean_long_short=0.0015,
            valid_dates=100,
            total_dates=120,
            coverage=0.833,
            positive_ic_ratio=0.55,
        ),
        FactorMetrics(
            horizon=5,
            mean_ic=0.045,
            mean_rank_ic=0.055,
            ic_ir=1.1,
            rank_ic_ir=1.4,
            mean_long_short=0.007,
            valid_dates=100,
            total_dates=120,
            coverage=0.833,
            positive_ic_ratio=0.60,
        ),
    ]

    result_b = FactorRunResult(
        run_contract=sample_factor_result.run_contract,
        factor_definition=FactorDefinition(
            name="test_momentum_v2",
            primary=FeatureRef(name="momentum", node_id="m10", dtype="float64"),
            direction=1,
            evaluation=FactorEvaluationSpec(horizons=(1, 5), quantiles=5, minimum_breadth=5),
            family="momentum",
        ),
        metrics=tuple(metrics_b),
        daily_records=tuple(),
        layer_records=tuple(),
        causality={"status": "passed"},
        exposure_report={"status": "not_requested"},
        classification="Passed",
    )

    comparisons = compare_factor_metrics(sample_factor_result, result_b)

    assert len(comparisons) == 2  # Two common horizons

    # Check horizon 1 comparison
    comp1 = comparisons[0]
    assert comp1.horizon == 1
    assert comp1.factor_a_name == "test_momentum"
    assert comp1.factor_b_name == "test_momentum_v2"
    assert comp1.ic_diff == pytest.approx(0.005, abs=0.001)
    assert comp1.rank_ic_diff == pytest.approx(0.005, abs=0.001)


def test_rank_factors_by_metric(sample_factor_result):
    """Test factor ranking by metric."""
    # Create multiple results
    results = [sample_factor_result]

    for i in range(3):
        new_result = FactorRunResult(
            run_contract=sample_factor_result.run_contract,
            factor_definition=FactorDefinition(
                name=f"test_factor_{i}",
                primary=FeatureRef(name="test", node_id=f"t{i}", dtype="float64"),
                direction=1,
                evaluation=FactorEvaluationSpec(horizons=(1, 5)),
                family="test",
            ),
            metrics=(
                FactorMetrics(
                    horizon=1,
                    mean_ic=0.02 + i * 0.01,
                    mean_rank_ic=0.03 + i * 0.01,
                    ic_ir=0.5 + i * 0.2,
                    rank_ic_ir=0.7 + i * 0.2,
                    mean_long_short=0.001 + i * 0.001,
                    valid_dates=100,
                    total_dates=120,
                    coverage=0.8,
                    positive_ic_ratio=0.55,
                ),
            ),
            daily_records=tuple(),
            layer_records=tuple(),
            causality={"status": "passed"},
            exposure_report={"status": "not_requested"},
            classification="Passed",
        )
        results.append(new_result)

    ranked = rank_factors_by_metric(results, "mean_ic", horizon=1)

    assert len(ranked) == 4
    assert ranked[0]["factor_name"] == "test_factor_2"  # Highest IC
    assert ranked[-1]["factor_name"] == "test_factor_0"  # Lowest IC

    # Verify descending order
    ics = [r["value"] for r in ranked]
    assert ics == sorted(ics, reverse=True)


def test_filter_qualified_factors(sample_factor_result):
    """Test filtering qualified factors."""
    # Create results with varying quality
    results = []

    for i in range(5):
        metrics = (
            FactorMetrics(
                horizon=1,
                mean_ic=0.01 + i * 0.01,
                mean_rank_ic=0.02 + i * 0.01,
                ic_ir=0.3 + i * 0.2,
                rank_ic_ir=0.5 + i * 0.2,
                mean_long_short=0.001,
                valid_dates=100,
                total_dates=120,
                coverage=0.7 + i * 0.05,
                positive_ic_ratio=0.5,
            ),
        )

        result = FactorRunResult(
            run_contract=sample_factor_result.run_contract,
            factor_definition=FactorDefinition(
                name=f"factor_{i}",
                primary=FeatureRef(name="test", node_id=f"t{i}", dtype="float64"),
                direction=1,
                evaluation=FactorEvaluationSpec(horizons=(1,)),
                family="test",
            ),
            metrics=metrics,
            daily_records=tuple(),
            layer_records=tuple(),
            causality={"status": "passed"},
            exposure_report={"status": "not_requested"},
            classification="Passed" if i >= 2 else "Unmet",
        )
        results.append(result)

    # Filter with IC threshold
    qualified = filter_qualified_factors(
        results,
        min_ic=0.03,
        classification=None,  # Don't filter by classification
    )

    assert len(qualified) == 3  # factors 2, 3, 4 have IC >= 0.03

    # Filter with IC and classification
    qualified_passed = filter_qualified_factors(results, min_ic=0.03, classification="Passed")

    assert len(qualified_passed) == 3  # Same three pass both criteria


def test_extract_daily_ic_series(sample_factor_result):
    """Test extracting daily IC time series."""
    series = extract_daily_ic_series(sample_factor_result, horizon=1)

    assert len(series) == 3
    assert all(r["horizon"] == 1 for r in series)
    assert series[0]["trade_date"] == "2024-01-02"
    assert series[0]["ic"] == 0.05


def test_calculate_rolling_ic_stats():
    """Test rolling IC statistics calculation."""
    daily_records = [{"trade_date": f"2024-01-{i:02d}", "ic": 0.01 * i, "rank_ic": 0.02 * i} for i in range(1, 31)]

    rolling_stats = calculate_rolling_ic_stats(daily_records, window=5)

    assert len(rolling_stats) == 26  # 30 - 5 + 1
    assert rolling_stats[0]["date"] == "2024-01-05"

    # Check statistics are calculated
    for stat in rolling_stats:
        assert "rolling_mean_ic" in stat
        assert "rolling_std_ic" in stat
        assert "rolling_ir" in stat


def test_generate_research_report(sample_factor_result, tmp_path):
    """Test research report generation."""
    results = [sample_factor_result]

    # Create additional results
    for i in range(3):
        new_result = FactorRunResult(
            run_contract=sample_factor_result.run_contract,
            factor_definition=FactorDefinition(
                name=f"test_factor_{i}",
                primary=FeatureRef(name="test", node_id=f"t{i}", dtype="float64"),
                direction=1,
                evaluation=FactorEvaluationSpec(horizons=(1, 5)),
                family="momentum" if i % 2 == 0 else "volume",
            ),
            metrics=(
                FactorMetrics(
                    horizon=1,
                    mean_ic=0.02,
                    mean_rank_ic=0.03,
                    ic_ir=0.5,
                    rank_ic_ir=0.7,
                    mean_long_short=0.001,
                    valid_dates=100,
                    total_dates=120,
                    coverage=0.8,
                    positive_ic_ratio=0.55,
                ),
            ),
            daily_records=tuple(),
            layer_records=tuple(),
            causality={"status": "passed"},
            exposure_report={"status": "not_requested"},
            classification="Unmet" if i % 2 == 0 else "Passed",
        )
        results.append(new_result)

    output_path = tmp_path / "research_report.json"
    report = generate_research_report(results, output_path=output_path)

    assert report["total_factors"] == 4
    assert "classification_counts" in report
    assert report["classification_counts"]["Passed"] == 2  # sample + factor_1
    assert report["classification_counts"]["Unmet"] == 2  # factor_0 + factor_2

    assert "family_counts" in report
    assert report["family_counts"]["momentum"] == 3  # Original + factor_0, factor_2
    assert report["family_counts"]["volume"] == 1

    assert "rankings" in report
    assert "factors" in report
    assert len(report["factors"]) == 4

    # Check file was written
    assert output_path.exists()

    import json

    saved_report = json.loads(output_path.read_text(encoding="utf-8"))
    assert saved_report["total_factors"] == 4


def test_factor_comparison_to_dict():
    """Test FactorComparison serialization."""
    comp = FactorComparison(
        factor_a_name="a",
        factor_b_name="b",
        horizon=5,
        ic_diff=0.01,
        rank_ic_diff=0.02,
        ic_ir_diff=0.1,
        rank_ic_ir_diff=0.2,
        long_short_diff=0.001,
        coverage_diff=0.05,
        significant=True,
    )

    data = comp.to_dict()

    assert data["factor_a"] == "a"
    assert data["factor_b"] == "b"
    assert data["horizon"] == 5
    assert data["ic_diff"] == 0.01
    assert data["significant"] is True


def test_rolling_stats_sort_dates_preserve_missing_windows_and_use_sample_std():
    records = [
        {"trade_date": "2024-01-04", "ic": 0.4},
        {"trade_date": "2024-01-02", "ic": None},
        {"trade_date": "2024-01-01", "ic": 0.1},
        {"trade_date": "2024-01-03", "ic": 0.2},
    ]
    stats = calculate_rolling_ic_stats(records, window=2)
    assert [item["date"] for item in stats] == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert stats[0]["rolling_mean_ic"] is None
    assert stats[1]["rolling_ir"] is None
    assert stats[2]["rolling_mean_ic"] == pytest.approx(0.3)
    assert stats[2]["rolling_std_ic"] == pytest.approx(math.sqrt(0.02))
    with pytest.raises(ValueError, match="unique dates"):
        calculate_rolling_ic_stats(records + [records[0]], window=2)
    with pytest.raises(ValueError, match="at least 2"):
        calculate_rolling_ic_stats(records, window=0)


def test_rank_and_report_keep_different_datasets_separate(sample_factor_result):
    other = replace(sample_factor_result, run_contract=replace(sample_factor_result.run_contract, dataset_id="other"))
    with pytest.raises(ValueError, match="contract mismatch"):
        compare_factor_metrics(sample_factor_result, other)
    with pytest.raises(ValueError, match="comparable"):
        rank_factors_by_metric([sample_factor_result, other], "mean_ic")
    report = generate_research_report([sample_factor_result, other])
    assert len(report["comparison_groups"]) == 2
    assert report["rankings"]["mean_ic"] == []
    assert "5" in report["comparison_groups"][0]["rankings_by_horizon"]
    variant = replace(
        sample_factor_result,
        run_contract=replace(
            sample_factor_result.run_contract,
            factor_direction=-1,
            read_lookback=21,
            preprocessing={"operations": ["zscore"]},
            qualification_horizon=5,
            thresholds={"min_mean_rank_ic": 0.05},
        ),
    )
    assert len(compare_factor_metrics(sample_factor_result, variant)) == 2
    assert len(generate_research_report([sample_factor_result, variant])["comparison_groups"]) == 1


def test_rank_selects_common_horizon_and_drops_invalid_nonfinite(sample_factor_result):
    other = replace(sample_factor_result, metrics=(sample_factor_result.metrics[1],))
    ranked = rank_factors_by_metric([sample_factor_result, other], "mean_rank_ic")
    assert [row["horizon"] for row in ranked] == [5, 5]
    invalid = replace(sample_factor_result, classification="Invalid")
    nonfinite = replace(sample_factor_result, metrics=(replace(sample_factor_result.metrics[0], mean_ic=float("nan")),))
    assert rank_factors_by_metric([invalid, nonfinite], "mean_ic") == []
    assert filter_qualified_factors([invalid, nonfinite], min_ic=0.01, classification=None) == []


def test_paired_rank_ic_significance_uses_common_dates_and_hac(sample_factor_result):
    dates = pd.bdate_range("2024-01-01", periods=80)
    noise = np.random.default_rng(123).normal(0, 0.01, len(dates))
    a_records = tuple(
        {"trade_date": str(date.date()), "horizon": 5, "rank_ic": 0.04 + value} for date, value in zip(dates, noise)
    )
    b_records = tuple({"trade_date": str(date.date()), "horizon": 5, "rank_ic": 0.0} for date in dates[10:])
    a = replace(sample_factor_result, daily_records=tuple(reversed(a_records)))
    b = replace(sample_factor_result, daily_records=b_records)
    comparison = compare_factor_metrics(a, b)[1]
    assert comparison.test_status == "computed"
    assert comparison.paired_dates == 70
    assert comparison.hac_lags >= 4
    assert comparison.significant
    assert comparison.p_value < 0.05
    assert comparison.paired_mean_rank_ic_diff == pytest.approx(float((0.04 + noise[10:]).mean()))
    reverse = compare_factor_metrics(b, a)[1]
    assert reverse.p_value == pytest.approx(comparison.p_value)
    equal = compare_factor_metrics(a, a)[1]
    assert equal.test_status == "degenerate_variance"
    assert not equal.significant
    assert equal.p_value is None
    assert compare_factor_metrics(a, replace(b, daily_records=b_records[:5]))[1].test_status == "insufficient_samples"


def test_result_artifacts_reject_mixed_run_identity(sample_factor_result, tmp_path):
    import json

    from factor_runtime.reporting import load_factor_result, write_factor_artifacts

    write_factor_artifacts(sample_factor_result, tmp_path)
    loaded = load_factor_result(tmp_path)
    assert loaded.run_contract_hash == sample_factor_result.run_contract_hash
    contract_path = tmp_path / "run_contract.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    contract["dataset_id"] = "another-run"
    contract_path.write_text(json.dumps(contract), encoding="utf-8")
    with pytest.raises(ValueError, match="identity mismatch"):
        load_factor_result(tmp_path)
