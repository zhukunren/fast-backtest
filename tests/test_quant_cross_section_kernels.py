from __future__ import annotations

import numpy as np

from quant_runtime.cross_section import bucketize, neutralize, rank_average, winsorize, zscore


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
