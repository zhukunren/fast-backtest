from __future__ import annotations

import json

import numpy as np
import pytest

from quant_runtime.cross_section import bucketize, neutralize, rank_average, winsorize, zscore
from quant_runtime.exceptions import ContractError


def test_cross_section_kernels_handle_ties_nan_and_stable_buckets() -> None:
    rows = (np.arange(4, dtype=np.int64),)
    values = np.asarray([1.0, 1.0, 3.0, np.nan])
    ranks = rank_average(values, rows)
    assert np.allclose(ranks[:3], [1.5, 1.5, 3.0], equal_nan=True)
    assert np.isnan(ranks[3])
    buckets = bucketize(values, rows, quantiles=2, stock_codes=("B", "A", "C", "D"), asset_id_by_row=np.arange(4))
    assert np.array_equal(buckets[:3], [1.0, 1.0, 2.0])
    transformed = winsorize(np.asarray([0.0, 1.0, 2.0, 100.0]), rows, lower=0.0, upper=0.75)
    assert transformed[-1] == 26.5
    standardized = zscore(np.asarray([1.0, 2.0, 3.0, 4.0]), rows)
    assert np.isclose(np.mean(standardized), 0.0)


def test_neutralization_returns_residuals_and_rank_diagnostics() -> None:
    rows = (np.arange(5, dtype=np.int64),)
    exposure = np.asarray([[1.0], [2.0], [3.0], [4.0], [5.0]])
    values = 2.0 + 4.0 * exposure[:, 0] + np.asarray([-1.0, 0.5, 0.0, -0.5, 1.0])
    result = neutralize(values, exposure, rows, min_samples=3)
    assert np.isfinite(result.residual).all()
    assert result.diagnostics[0]["status"] == "ok"
    assert result.diagnostics[0]["rank"] == 2


def test_percentile_rank_uses_finite_breadth_for_each_date() -> None:
    values = np.array([1., 1., 3., np.nan, 5., 8.])
    result = rank_average(values, (np.arange(4), np.arange(4, 6)), pct=True)
    np.testing.assert_allclose(result, [.5, .5, 1., np.nan, .5, 1.], equal_nan=True)


def test_grouped_weighted_neutralization_excludes_missing_groups_and_bad_weights() -> None:
    values = np.array([1., 3., 2., 8., 99., 100.])
    weights = np.array([1., 3., 2., 1., 1., 0.])
    groups = np.array([1., 1., 2., 2., np.nan, 1.])
    result = neutralize(
        values, np.empty((6, 0)), (np.arange(6),),
        min_samples=2, weights=weights, groups=groups,
    )
    np.testing.assert_allclose(result.residual, [-1.5, .5, -2., 4., np.nan, np.nan], equal_nan=True)
    assert result.diagnostics[0]["samples"] == 4


def test_neutralization_rejects_non_vector_groups() -> None:
    with pytest.raises(ContractError, match="groups must be row-aligned"):
        neutralize(np.arange(4.), np.empty((4, 0)), (np.arange(4),), groups=np.zeros((4, 1)))


def test_neutralization_reports_ols_exposure_diagnostics() -> None:
    rows = (np.arange(6, dtype=np.int64),)
    exposure = np.arange(1., 7.)[:, None]
    values = 3.0 + 1.75 * exposure[:, 0] + np.array([-.8, .4, .2, -.3, .7, -.2])
    result = neutralize(values, exposure, rows, min_samples=3, exposure_names=("size",))

    design = np.column_stack((np.ones(len(values)), exposure))
    beta = np.linalg.lstsq(design, values, rcond=None)[0]
    expected_residual = values - design @ beta
    expected_r_squared = 1.0 - np.sum(expected_residual ** 2) / np.sum((values - values.mean()) ** 2)
    diagnostic = result.diagnostics[0]

    np.testing.assert_allclose(result.residual, expected_residual)
    assert diagnostic["status"] == "ok"
    assert diagnostic["candidate_samples"] == 6
    assert diagnostic["fitted_samples"] == 6
    assert diagnostic["excluded_samples"] == 0
    assert diagnostic["residual_samples"] == 6
    assert diagnostic["group_count"] == 1
    assert diagnostic["fitted_group_count"] == 1
    assert diagnostic["status_counts"] == {
        "ok": 1,
        "insufficient_samples": 0,
        "rank_deficiency": 0,
        "rank_deficiency_allowed": 0,
        "zero_rank_deficiency": 0,
    }
    assert diagnostic["weighted"] is False
    assert diagnostic["grouped"] is False
    assert diagnostic["effective_sample_weight"] == 6.0
    assert diagnostic["r_squared"] == pytest.approx(expected_r_squared)
    assert diagnostic["explained_variance"] == pytest.approx(expected_r_squared)
    assert diagnostic["residual_mean"] == pytest.approx(0.0, abs=1e-12)
    assert diagnostic["residual_std"] == pytest.approx(float(np.std(expected_residual)))
    assert diagnostic["coefficient_status"] == "identified"
    assert diagnostic["mean_intercept"] == pytest.approx(beta[0])
    assert diagnostic["mean_coefficients"] == {"size": pytest.approx(beta[1])}
    assert diagnostic["exposure_correlations"]["size"]["pre"] == pytest.approx(
        float(np.corrcoef(values, exposure[:, 0])[0, 1]),
    )
    assert diagnostic["exposure_correlations"]["size"]["post"] == pytest.approx(0.0, abs=1e-12)
    json.dumps(diagnostic, allow_nan=False)


def test_neutralization_reports_weighted_fit_quality_and_correlations() -> None:
    rows = (np.arange(5, dtype=np.int64),)
    exposure = np.arange(5., dtype=float)[:, None]
    values = np.array([1.0, 1.5, 4.0, 4.7, 7.0])
    weights = np.array([1.0, 9.0, 2.0, 4.0, 3.0])
    result = neutralize(
        values,
        exposure,
        rows,
        min_samples=3,
        weights=weights,
        exposure_names=("beta",),
    )

    design = np.column_stack((np.ones(len(values)), exposure))
    beta = np.linalg.lstsq(design * np.sqrt(weights)[:, None], values * np.sqrt(weights), rcond=None)[0]
    expected_residual = values - design @ beta
    weighted_mean = np.average(values, weights=weights)
    expected_r_squared = 1.0 - np.sum(weights * expected_residual ** 2) / np.sum(weights * (values - weighted_mean) ** 2)
    diagnostic = result.diagnostics[0]

    np.testing.assert_allclose(result.residual, expected_residual)
    assert diagnostic["weighted"] is True
    assert diagnostic["effective_sample_weight"] == pytest.approx(float(weights.sum()))
    assert diagnostic["r_squared"] == pytest.approx(expected_r_squared)
    assert diagnostic["coefficient_status"] == "identified"
    assert diagnostic["mean_intercept"] == pytest.approx(beta[0])
    assert diagnostic["mean_coefficients"] == {"beta": pytest.approx(beta[1])}
    assert diagnostic["exposure_correlations"]["beta"]["post"] == pytest.approx(0.0, abs=1e-12)
    json.dumps(diagnostic, allow_nan=False)


def test_grouped_weighted_neutralization_aggregates_within_group_diagnostics() -> None:
    rows = (np.arange(8, dtype=np.int64),)
    exposure = np.tile(np.arange(1., 5.), 2)[:, None]
    values = np.concatenate((
        5.0 + 2.0 * exposure[:4, 0] + np.array([-.5, .1, .2, -.4]),
        -4.0 + 4.0 * exposure[4:, 0] + np.array([.3, -.2, .4, -.5]),
    ))
    weights = np.array([1., 2., 1., 3., 2., 1., 4., 1.])
    groups = np.array(["energy"] * 4 + ["technology"] * 4)
    result = neutralize(
        values,
        exposure,
        rows,
        min_samples=3,
        weights=weights,
        groups=groups,
        exposure_names=("size",),
    )

    design = np.column_stack((np.ones(len(values)), exposure))
    expected_residual = np.empty(len(values))
    betas = []
    sse = 0.0
    sst = 0.0
    for indexes in (np.arange(4), np.arange(4, 8)):
        group_design = design[indexes]
        group_weights = weights[indexes]
        group_values = values[indexes]
        beta = np.linalg.lstsq(
            group_design * np.sqrt(group_weights)[:, None],
            group_values * np.sqrt(group_weights),
            rcond=None,
        )[0]
        group_residual = group_values - group_design @ beta
        expected_residual[indexes] = group_residual
        betas.append(beta)
        group_mean = np.average(group_values, weights=group_weights)
        sse += float(np.sum(group_weights * group_residual ** 2))
        sst += float(np.sum(group_weights * (group_values - group_mean) ** 2))
    average_beta = np.average(np.asarray(betas), axis=0, weights=np.array([weights[:4].sum(), weights[4:].sum()]))
    diagnostic = result.diagnostics[0]

    np.testing.assert_allclose(result.residual, expected_residual)
    assert diagnostic["grouped"] is True
    assert diagnostic["group_count"] == 2
    assert diagnostic["fitted_group_count"] == 2
    assert diagnostic["status_counts"] == {
        "ok": 2,
        "insufficient_samples": 0,
        "rank_deficiency": 0,
        "rank_deficiency_allowed": 0,
        "zero_rank_deficiency": 0,
    }
    assert diagnostic["r_squared"] == pytest.approx(1.0 - sse / sst)
    assert diagnostic["coefficient_status"] == "identified"
    assert diagnostic["mean_intercept"] == pytest.approx(average_beta[0])
    assert diagnostic["mean_coefficients"] == {"size": pytest.approx(average_beta[1])}
    assert diagnostic["exposure_correlations"]["size"]["post"] == pytest.approx(0.0, abs=1e-12)
    json.dumps(diagnostic, allow_nan=False)


def test_neutralization_diagnostics_remain_json_safe_for_incomplete_and_rank_deficient_data() -> None:
    rows = (np.arange(5, dtype=np.int64),)
    values = np.array([1., 2., 3., 4., 5.])
    rank_deficient = np.array([[1.], [1.], [1.], [np.nan], [np.nan]])
    result = neutralize(
        values,
        rank_deficient,
        rows,
        min_samples=3,
        exposure_names=("constant",),
    )
    diagnostic = result.diagnostics[0]

    assert np.isnan(result.residual).all()
    assert diagnostic["status"] == "missing"
    assert diagnostic["candidate_samples"] == 3
    assert diagnostic["fitted_samples"] == 0
    assert diagnostic["excluded_samples"] == 3
    assert diagnostic["residual_samples"] == 0
    assert diagnostic["status_counts"] == {
        "ok": 0,
        "insufficient_samples": 0,
        "rank_deficiency": 1,
        "rank_deficiency_allowed": 0,
        "zero_rank_deficiency": 0,
    }
    assert diagnostic["r_squared"] is None
    assert diagnostic["mean_intercept"] is None
    assert diagnostic["mean_coefficients"] == {"constant": None}
    assert diagnostic["exposure_correlations"] == {"constant": {"pre": None, "post": None}}
    json.dumps(diagnostic, allow_nan=False)

    zero_result = neutralize(
        values,
        rank_deficient,
        rows,
        min_samples=3,
        rank_deficiency="zero",
        exposure_names=("constant",),
    )
    zero_diagnostic = zero_result.diagnostics[0]
    np.testing.assert_allclose(zero_result.residual, [0., 0., 0., np.nan, np.nan], equal_nan=True)
    assert zero_diagnostic["status"] == "zero_rank_deficiency"
    assert zero_diagnostic["fitted_samples"] == 0
    assert zero_diagnostic["residual_samples"] == 3
    assert zero_diagnostic["residual_std"] == 0.0
    assert zero_diagnostic["status_counts"] == {
        "ok": 0,
        "insufficient_samples": 0,
        "rank_deficiency": 0,
        "rank_deficiency_allowed": 0,
        "zero_rank_deficiency": 1,
    }
    json.dumps(zero_diagnostic, allow_nan=False)

    incomplete = neutralize(
        values,
        np.array([[1.], [2.], [np.nan], [np.nan], [np.nan]]),
        rows,
        min_samples=3,
        exposure_names=("size",),
    )
    incomplete_diagnostic = incomplete.diagnostics[0]
    assert incomplete_diagnostic["candidate_samples"] == 2
    assert incomplete_diagnostic["status_counts"] == {
        "ok": 0,
        "insufficient_samples": 1,
        "rank_deficiency": 0,
        "rank_deficiency_allowed": 0,
        "zero_rank_deficiency": 0,
    }
    json.dumps(incomplete_diagnostic, allow_nan=False)

    allowed = neutralize(
        values,
        rank_deficient,
        rows,
        min_samples=3,
        rank_deficiency="allow",
        exposure_names=("constant",),
    )
    allowed_diagnostic = allowed.diagnostics[0]
    assert np.isfinite(allowed.residual[:3]).all()
    assert allowed_diagnostic["status"] == "ok"
    assert allowed_diagnostic["status_counts"] == {
        "ok": 0,
        "insufficient_samples": 0,
        "rank_deficiency": 0,
        "rank_deficiency_allowed": 1,
        "zero_rank_deficiency": 0,
    }
    assert allowed_diagnostic["coefficient_status"] == "rank_deficient"
    assert allowed_diagnostic["mean_intercept"] is None
    assert allowed_diagnostic["mean_coefficients"] == {"constant": None}
    json.dumps(allowed_diagnostic, allow_nan=False)


def test_neutralization_validates_exposure_names() -> None:
    values = np.arange(4., dtype=float)
    exposures = np.column_stack((values, values + 1.0))
    with pytest.raises(ContractError, match="one name per exposure column"):
        neutralize(values, exposures, (np.arange(4),), exposure_names=("size",))
    with pytest.raises(ContractError, match="must be unique"):
        neutralize(values, exposures, (np.arange(4),), exposure_names=("size", "size"))
