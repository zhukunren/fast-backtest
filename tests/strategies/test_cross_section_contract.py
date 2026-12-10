from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest

from core.panel_native import ColumnStore, PricePanel
from quant_runtime.exceptions import ExecutionError
from strategies.api import CrossSectionSpec
from strategies.cross_section import apply_cross_section


def cross_section_frame() -> pd.DataFrame:
    frames = []
    for index in range(8):
        frames.append(
            pd.DataFrame(
                {
                    "stock_code": f"{index:06d}.SZ",
                    "trade_date": pd.bdate_range("2025-01-02", periods=4),
                    "open": 10.0,
                    "high": 11.0,
                    "low": 9.0,
                    "close": 10.0,
                    "volume": 1000.0,
                    "value": index * 0.7 + np.array([0.1, 0.5, -0.4, 0.9]) * ((index % 3) + 1),
                    "exposure": float(index),
                    "weight": float(index + 1),
                    "sector": "A" if index < 4 else "B",
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


@pytest.mark.parametrize("ddof", [0, 1, 2])
def test_numeric_zscore_matches_original_transform_exactly(ddof):
    frame = cross_section_frame().drop(index=[0, 5]).reset_index(drop=True)
    frame.loc[[3, 6], "value"] = [np.nan, np.inf]
    frame["included"] = frame.index % 4 != 0
    panel = PricePanel.from_frame(frame)
    spec = CrossSectionSpec.from_value(
        {
            "source_col": "value",
            "output_col": "zscore",
            "method": "zscore",
            "ddof": ddof,
            "min_samples": 3,
            "sample": {"mask_col": "included"},
        },
        index=0,
    )
    values = panel.columns["value"]
    series = pd.Series(values).where(np.isfinite(values) & panel.columns["included"])
    grouped = series.groupby(panel.index.date_id_by_row, sort=False, dropna=False)
    std = grouped.transform(lambda group: group.std(ddof=ddof))
    expected = ((series - grouped.transform("mean")) / std.where(std.ne(0))).where(grouped.transform("count") >= 3)
    store = ColumnStore(panel)
    apply_cross_section(panel, store, [spec])
    np.testing.assert_array_equal(store.column("zscore"), expected.to_numpy())


@pytest.mark.parametrize("bounds", [(0.15, 0.72), (0.0, 1.0)])
def test_group_winsorization_matches_separate_quantiles_exactly(bounds):
    frame = cross_section_frame().drop(index=[0, 5]).reset_index(drop=True)
    frame.loc[[3, 6, 7], "value"] = [np.nan, np.inf, -np.inf]
    panel = PricePanel.from_frame(frame)
    lower, upper = bounds
    values = panel.columns["value"]
    source = pd.Series(values).where(np.isfinite(values))
    grouped = source.groupby([panel.index.date_id_by_row, panel.columns["sector"]], sort=False, dropna=False)
    expected = source.clip(
        lower=grouped.transform(lambda group: group.quantile(lower)),
        upper=grouped.transform(lambda group: group.quantile(upper)),
    )
    store = ColumnStore(panel)
    apply_cross_section(
        panel,
        store,
        [
            {
                "source_col": "value",
                "output_col": "clipped",
                "method": "winsorize",
                "group_by": ["sector"],
                "lower_quantile": lower,
                "upper_quantile": upper,
            }
        ],
    )
    np.testing.assert_array_equal(store.column("clipped"), expected.to_numpy())


@pytest.mark.parametrize("weighted", [False, True])
@pytest.mark.parametrize("intercept", [False, True])
def test_declared_neutralize_matches_manual_fit_and_parallel_exact(weighted, intercept):
    frame = cross_section_frame()
    panel = PricePanel.from_frame(frame)
    spec = CrossSectionSpec.from_value(
        {
            "source_col": "value",
            "output_col": "residual",
            "method": "neutralize",
            "exposure_cols": ["exposure"],
            "weight_col": "weight" if weighted else "",
            "fit_intercept": intercept,
        },
        index=0,
    )
    assert CrossSectionSpec.from_value(spec.to_dict()) == spec
    sequential, parallel = ColumnStore(panel), ColumnStore(panel)
    apply_cross_section(panel, sequential, [spec])
    with ThreadPoolExecutor(max_workers=2) as executor:
        apply_cross_section(panel, parallel, [spec], parallel_executor=executor, parallel_workers=2)
    np.testing.assert_array_equal(sequential.column("residual"), parallel.column("residual"))
    for _, positions in frame.groupby("trade_date", sort=False).indices.items():
        sample = frame.iloc[positions]
        x = sample[["exposure"]].to_numpy()
        if intercept:
            x = np.column_stack((np.ones(len(sample)), x))
        y = sample["value"].to_numpy()
        w = sample["weight"].to_numpy() if weighted else np.ones(len(sample))
        # The normal equations provide an independent small-fixture oracle.
        beta = np.linalg.solve(x.T @ (w[:, None] * x), x.T @ (w * y))
        np.testing.assert_allclose(sequential.column("residual")[positions], y - x @ beta, atol=1e-12)


def test_weight_and_rank_deficiency_failures_do_not_fabricate_residuals():
    frame = cross_section_frame()
    frame["exposure"] = 1.0
    frame.loc[0, "weight"] = -1
    panel = PricePanel.from_frame(frame)
    metadata = {
        "source_col": "value",
        "output_col": "residual",
        "method": "neutralize",
        "exposure_cols": ["exposure"],
        "weight_col": "weight",
        "rank_deficiency": "nan",
    }
    store = ColumnStore(panel)
    apply_cross_section(panel, store, [metadata])
    assert np.isnan(store.column("residual")).all()
    with pytest.raises(ExecutionError, match="rank-deficient"):
        apply_cross_section(panel, ColumnStore(panel), [{**metadata, "rank_deficiency": "error"}])


@pytest.mark.parametrize(
    "method, expected",
    [
        ("average", [1.5, 1.5, 3.0]),
        ("ordinal", [1.0, 2.0, 3.0]),
        ("min", [1.0, 1.0, 3.0]),
        ("max", [2.0, 2.0, 3.0]),
        ("dense", [1.0, 1.0, 2.0]),
    ],
)
def test_uniform_rank_methods_and_denominators(method, expected):
    frame = cross_section_frame().groupby("stock_code", sort=False).head(1).iloc[:4].copy()
    frame["value"] = [2.0, 2.0, 1.0, np.nan]
    panel = PricePanel.from_frame(frame)
    store = ColumnStore(panel)
    apply_cross_section(
        panel,
        store,
        [
            {
                "source_col": "value",
                "output_col": "rank",
                "pct_col": "pct",
                "count_col": "n",
                "method": "rank",
                "rank_method": method,
                "denominator": "population",
            },
            {"source_col": "value", "output_col": "valid_mean", "method": "mean"},
            {"source_col": "value", "output_col": "population_mean", "method": "mean", "denominator": "population"},
        ],
    )
    np.testing.assert_array_equal(store.column("rank")[:3], expected)
    np.testing.assert_array_equal(store.column("pct")[:3], np.asarray(expected) / 4)
    np.testing.assert_array_equal(store.column("n")[:3], [3, 3, 3])
    assert np.isnan(store.column("rank")[3])
    np.testing.assert_allclose(store.column("valid_mean"), 5 / 3)
    np.testing.assert_allclose(store.column("population_mean"), 5 / 4)


def test_categorical_exposures_are_encoded_and_weighted_not_treated_as_numbers():
    frame = cross_section_frame().groupby("stock_code", sort=False).head(1).iloc[:4].copy()
    frame["value"] = [1.0, 3.0, 10.0, 14.0]
    frame["sector"] = ["A", "A", "B", "B"]
    frame["weight"] = [1.0, 3.0, 1.0, 1.0]
    panel = PricePanel.from_frame(frame)
    store = ColumnStore(panel)
    apply_cross_section(
        panel,
        store,
        [
            {
                "source_col": "value",
                "output_col": "residual",
                "method": "neutralize",
                "categorical_exposure_cols": ["sector"],
                "weight_col": "weight",
            }
        ],
    )
    np.testing.assert_allclose(store.column("residual"), [-1.5, 0.5, -2.0, 2.0], atol=1e-12)


def test_method_specific_fields_are_rejected_and_graph_resolves_dependencies():
    for extra in ({"weight_col": "w"}, {"fit_intercept": True}, {"lower_quantile": 0.01}):
        with pytest.raises(ValueError, match="unknown"):
            CrossSectionSpec.from_value({"source_col": "value", "output_col": "rank", "method": "rank", **extra})
    panel = PricePanel.from_frame(cross_section_frame())
    store = ColumnStore(panel)
    report = apply_cross_section(
        panel,
        store,
        [
            {"source_col": "rank", "output_col": "rank_mean", "method": "mean"},
            {"source_col": "value", "output_col": "rank", "method": "rank"},
        ],
    )
    np.testing.assert_allclose(store.column("rank_mean"), 4.5)
    assert report["output_columns"] == ("rank_mean", "rank")


def test_main_panel_scheduler_uses_the_shared_date_graph(monkeypatch):
    from types import ModuleType, SimpleNamespace

    from backtest.runners.batch_support import execute_panel_plan
    from strategies import cross_section
    from strategies.descriptor import LoadedStrategyDescriptor

    module = ModuleType("cross_section_scheduler_fixture")
    exec(
        """
import numpy as np
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch
STRATEGY_META = {"strategy_contract_version":"2.0", "execution_mode":"panel", "feature_scope":"stock",
                 "sort_spec":["-score"], "portfolio_num_j":1, "portfolio_num_i":1,
                 "cross_section_specs":[{"source_col":"score", "output_col":"rank", "method":"rank"}]}
class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    def compute_features(self, panel):
        return FeatureBatch(columns={"score":panel.column("close").copy()})
    def compute_signals(self, panel):
        return SignalBatch(buy_raw=np.zeros(panel.row_count,dtype=bool), sell_raw=np.zeros(panel.row_count,dtype=bool), columns={})
""",
        module.__dict__,
    )
    strategy = module.Strategy()
    descriptor = LoadedStrategyDescriptor.build(module_path=module.__name__, strategy=strategy, module=module)
    panel = PricePanel.from_frame(cross_section_frame())
    observed = []
    original = cross_section.apply_cross_section

    def observe(*args, **kwargs):
        observed.append((kwargs.get("parallel_workers"), kwargs.get("parallel_executor") is not None))
        return original(*args, **kwargs)

    monkeypatch.setattr(cross_section, "apply_cross_section", observe)
    cfg = SimpleNamespace(
        performance=SimpleNamespace(kernel_threads=2, parallel_partition_threshold=1, parallel_partition_max=2)
    )
    store, _, _, _ = execute_panel_plan(
        panel=panel,
        panel_memory_bytes=panel.row_count * 128,
        descriptor=descriptor,
        strategy=strategy,
        spec=descriptor.spec,
        cfg=cfg,
        profile_timing=True,
        timings={},
    )
    assert observed == [(2, True)]
    np.testing.assert_allclose(store.column("rank"), 4.5)
