from __future__ import annotations

from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pandas.testing as pdt

from backtest.panel_native import ColumnStore, PricePanel
from strategies.market_features import (
    apply_cross_section_transforms,
    apply_market_features,
)
from strategies.advanced import CrossSectionTransformSpec
from strategies.spec import MarketAggregateSpec, MarketRankSpec


def _feature_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"],
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03"] * 3
            ),
            "open": [1.0] * 6,
            "high": [1.0] * 6,
            "low": [1.0] * 6,
            "close": [1.0] * 6,
            "volume": [1.0] * 6,
            "score": [10.0, 30.0, 20.0, np.nan, 20.0, 15.0],
            "is_up": [1.0, 1.0, 0.0, np.nan, 1.0, 0.0],
            "sector": ["tech", "tech", "finance", "finance", "tech", "tech"],
            "exposure": [1.0, 2.0, 2.0, 1.0, 3.0, 4.0],
        }
    )


def _market_spec() -> SimpleNamespace:
    return SimpleNamespace(
        use_market_features=True,
        market_rank_specs=(
            MarketRankSpec("score", "rank_desc", "pct_desc", "count_desc", False),
            MarketRankSpec("score", "rank_asc", "pct_asc", "count_asc", True),
        ),
        market_aggregate_specs=tuple(
            MarketAggregateSpec("is_up", f"agg_{agg}", agg)
            for agg in ("mean", "sum", "median", "count", "min", "max", "std")
        ),
        market_feature_passthrough_cols=("sector",),
    )


def _reference_market_columns(
    frame: pd.DataFrame,
    spec: SimpleNamespace,
) -> pd.DataFrame:
    expected = frame.copy()
    for item in spec.market_rank_specs:
        rank = pd.Series(np.nan, index=expected.index, dtype=float)
        pct = pd.Series(np.nan, index=expected.index, dtype=float)
        count = pd.Series(np.nan, index=expected.index, dtype=float)
        for _, positions in expected.groupby("trade_date", sort=True).groups.items():
            rows = np.asarray(list(positions), dtype=np.int64)
            values = pd.to_numeric(expected.loc[rows, item.feature_col], errors="coerce")
            valid_rows = rows[values.notna().to_numpy()]
            ordered = expected.loc[valid_rows, [item.feature_col, "stock_code"]].sort_values(
                [item.feature_col, "stock_code"],
                ascending=[item.ascending, True],
                kind="mergesort",
            )
            ranks = np.arange(1, len(ordered) + 1, dtype=np.int64)
            rank.loc[ordered.index] = ranks
            pct.loc[ordered.index] = ranks / len(ordered)
            count.loc[valid_rows] = len(valid_rows)
        if rank.notna().all():
            rank = rank.astype(np.int64)
            count = count.astype(np.int64)
        expected[item.rank_col] = rank
        expected[item.pct_col] = pct
        expected[item.count_col] = count

    for item in spec.market_aggregate_specs:
        values = pd.to_numeric(expected[item.source_col], errors="coerce")
        expected[item.output_col] = values.groupby(
            expected["trade_date"],
            sort=False,
        ).transform(item.agg)
    return expected


def _reference_cross_section(
    frame: pd.DataFrame,
    specs: tuple[CrossSectionTransformSpec, ...],
) -> pd.DataFrame:
    expected = frame.copy()
    for spec in specs:
        values = pd.to_numeric(expected[spec.source_col], errors="coerce")
        keys = [expected["trade_date"], *(expected[name] for name in spec.group_by)]
        grouped = values.groupby(keys, sort=False, dropna=False)
        if spec.method == "rank":
            output = grouped.rank(
                method="average",
                ascending=spec.ascending,
                na_option="keep",
            )
        elif spec.method == "pct_rank":
            output = grouped.rank(
                method="average",
                ascending=spec.ascending,
                na_option="keep",
                pct=True,
            )
        elif spec.method in {"winsorize", "winsorized_zscore"}:
            lower = grouped.transform(lambda item: item.quantile(spec.lower_quantile))
            upper = grouped.transform(lambda item: item.quantile(spec.upper_quantile))
            output = values.clip(lower=lower, upper=upper)
            if spec.method == "winsorized_zscore":
                clipped_grouped = output.groupby(keys, sort=False, dropna=False)
                mean = clipped_grouped.transform("mean")
                std = clipped_grouped.transform(lambda item: item.std(ddof=0))
                output = (output - mean) / std.where(std.ne(0))
        elif spec.method == "zscore":
            mean = grouped.transform("mean")
            std = grouped.transform(lambda item: item.std(ddof=0))
            output = (values - mean) / std.where(std.ne(0))
        elif spec.method == "neutralize":
            output = pd.Series(np.nan, index=expected.index, dtype=float)
            group_frame = pd.DataFrame(
                {"trade_date": expected["trade_date"], **{name: expected[name] for name in spec.group_by}}
            )
            group_names = ["trade_date", *spec.group_by]
            for positions in group_frame.groupby(group_names, sort=False, dropna=False).indices.values():
                rows = np.asarray(positions, dtype=np.int64)
                y = values.iloc[rows].to_numpy(dtype=float)
                x = expected.loc[rows, list(spec.exposure_cols)].apply(
                    pd.to_numeric,
                    errors="coerce",
                ).to_numpy(dtype=float)
                valid = np.isfinite(y) & np.isfinite(x).all(axis=1)
                if int(valid.sum()) <= x.shape[1] + 1:
                    continue
                design = np.column_stack((np.ones(int(valid.sum())), x[valid]))
                coefficients, *_ = np.linalg.lstsq(design, y[valid], rcond=None)
                valid_rows = rows[valid]
                output.loc[valid_rows] = y[valid] - design @ coefficients
        else:  # pragma: no cover - the contract rejects unsupported methods
            raise AssertionError(spec.method)
        expected[spec.output_col] = output.replace([np.inf, -np.inf], np.nan)
    return expected


def test_panel_native_market_columns_match_existing_dataframe_semantics() -> None:
    frame = _feature_frame()
    spec = _market_spec()
    expected = _reference_market_columns(frame, spec)

    panel = PricePanel.from_frame(frame)
    columns = ColumnStore(panel)
    diagnostics = apply_market_features(panel, columns, spec=spec)

    assert diagnostics["enabled"] is True
    for name in (
        "rank_desc",
        "pct_desc",
        "count_desc",
        "rank_asc",
        "pct_asc",
        "count_asc",
        "agg_mean",
        "agg_sum",
        "agg_median",
        "agg_count",
        "agg_min",
        "agg_max",
        "agg_std",
    ):
        actual = pd.Series(columns.column(name), name=name)
        wanted = expected[name].reset_index(drop=True)
        pdt.assert_series_equal(actual, wanted, check_names=True, check_dtype=True)
        assert columns.column(name).flags.writeable is False

    # Descending ties retain stock-code order, matching the old stable sort.
    assert columns.column("rank_desc")[[2, 4]].tolist() == [1.0, 2.0]


def test_panel_native_cross_section_matches_existing_dataframe_semantics() -> None:
    frame = _feature_frame()
    specs = (
        CrossSectionTransformSpec("score", "rank", "rank", group_by=("sector",)),
        CrossSectionTransformSpec("score", "pct_rank", "pct_rank", ascending=True),
        CrossSectionTransformSpec("score", "winsor", "winsorize", lower_quantile=0.2, upper_quantile=0.8),
        CrossSectionTransformSpec("score", "zscore", "zscore"),
        CrossSectionTransformSpec("score", "winsor_zscore", "winsorized_zscore", lower_quantile=0.2, upper_quantile=0.8),
        CrossSectionTransformSpec("score", "neutral", "neutralize", exposure_cols=("exposure",)),
    )
    expected = _reference_cross_section(frame, specs)
    panel = PricePanel.from_frame(frame)
    columns = ColumnStore(panel)
    diagnostics = apply_cross_section_transforms(panel, columns, specs)

    assert diagnostics["output_columns"] == tuple(spec.output_col for spec in specs)
    for spec in specs:
        pdt.assert_series_equal(
            pd.Series(columns.column(spec.output_col), name=spec.output_col),
            expected[spec.output_col].reset_index(drop=True),
            check_names=True,
            check_dtype=True,
            atol=0.0,
            rtol=0.0,
        )


def test_panel_native_market_and_cross_section_parallel_are_exactly_equivalent() -> None:
    frames = []
    source = _feature_frame()
    source_codes = tuple(source["stock_code"].drop_duplicates())
    for round_index in range(12):
        part = source.copy()
        part["trade_date"] = part["trade_date"] + pd.Timedelta(days=round_index * 3)
        code_map = {
            code: f"{300000 + round_index * len(source_codes) + offset:06d}.SZ"
            for offset, code in enumerate(source_codes)
        }
        part["stock_code"] = part["stock_code"].map(code_map)
        frames.append(part)
    frame = pd.concat(frames, ignore_index=True)
    frame = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel = PricePanel.from_frame(frame)
    specs = (
        CrossSectionTransformSpec("score", "rank", "rank", group_by=("sector",)),
        CrossSectionTransformSpec("score", "zscore", "zscore"),
    )
    sequential_market = ColumnStore(panel)
    sequential_cross = ColumnStore(panel)
    apply_market_features(panel, sequential_market, spec=_market_spec())
    apply_cross_section_transforms(panel, sequential_cross, specs)

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="test-market") as executor:
        parallel_market = ColumnStore(panel)
        parallel_cross = ColumnStore(panel)
        apply_market_features(
            panel,
            parallel_market,
            spec=_market_spec(),
            parallel_executor=executor,
            parallel_workers=3,
        )
        apply_cross_section_transforms(
            panel,
            parallel_cross,
            specs,
            parallel_executor=executor,
            parallel_workers=3,
        )

    for name in sequential_market.names:
        assert np.array_equal(
            sequential_market.column(name),
            parallel_market.column(name),
            equal_nan=True,
        )
    for name in sequential_cross.names:
        assert np.array_equal(
            sequential_cross.column(name),
            parallel_cross.column(name),
            equal_nan=True,
        )


def test_parallel_float_aggregates_match_pandas_groupby_exactly() -> None:
    rng = np.random.default_rng(20260906)
    frames = []
    source = _feature_frame()
    source_codes = tuple(source["stock_code"].drop_duplicates())
    for round_index in range(12):
        part = source.copy()
        part["trade_date"] = part["trade_date"] + pd.Timedelta(days=round_index * 3)
        code_map = {
            code: f"{310000 + round_index * len(source_codes) + offset:06d}.SZ"
            for offset, code in enumerate(source_codes)
        }
        part["stock_code"] = part["stock_code"].map(code_map)
        part["is_up"] = rng.normal(0.0, 0.03, len(part))
        frames.append(part)
    frame = pd.concat(frames, ignore_index=True).sort_values(
        ["stock_code", "trade_date"], kind="mergesort"
    ).reset_index(drop=True)
    panel = PricePanel.from_frame(frame)
    spec = SimpleNamespace(
        use_market_features=True,
        market_rank_specs=(),
        market_aggregate_specs=tuple(
            MarketAggregateSpec("is_up", f"float_{aggregation}", aggregation)
            for aggregation in ("mean", "sum", "median", "count", "min", "max", "std")
        ),
    )
    sequential = ColumnStore(panel)
    apply_market_features(panel, sequential, spec=spec)
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="test-market-float") as executor:
        parallel = ColumnStore(panel)
        apply_market_features(
            panel,
            parallel,
            spec=spec,
            parallel_executor=executor,
            parallel_workers=3,
        )
    for name in sequential.names:
        assert np.array_equal(
            sequential.column(name),
            parallel.column(name),
            equal_nan=True,
        ), name
