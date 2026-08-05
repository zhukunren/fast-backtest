from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.market_rank import (
    attach_market_rank_columns_to_panel,
    build_market_rank_store_from_feature_panel,
    market_features_enabled,
)
from core.exceptions import DataValidationError
from strategies.spec import MarketAggregateSpec, MarketRankSpec


pytestmark = pytest.mark.unit


def _spec(*, enabled: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        use_market_features=enabled,
        market_rank_specs=(
            MarketRankSpec(
                feature_col="score",
                rank_col="market_rank",
                pct_col="market_pct_rank",
                count_col="market_rank_count",
                ascending=False,
            ),
        ),
        market_aggregate_specs=(
            MarketAggregateSpec(
                source_col="is_up",
                output_col="market_up_ratio",
                agg="mean",
            ),
        ),
        market_feature_passthrough_cols=("sector",),
    )


def _feature_panel() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-02", "2024-01-03", "2024-01-03"],
            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ", "BBB.SZ"],
            "score": [10.0, 20.0, 30.0, 15.0],
            "is_up": [1.0, 0.0, 1.0, 1.0],
            "sector": ["tech", "finance", "tech", "finance"],
        }
    )


def test_market_features_enabled_is_explicit() -> None:
    assert market_features_enabled(_spec()) is True
    assert market_features_enabled(_spec(enabled=False)) is False
    assert market_features_enabled(None) is False


def test_build_market_rank_store_computes_ranks_and_aggregates() -> None:
    store = build_market_rank_store_from_feature_panel(
        feature_panel=_feature_panel(),
        stock_code_list=["BBB.SZ", "AAA.SZ"],
        spec=_spec(),
    )

    assert store is not None
    assert store.row_count == 4
    assert store.stock_count == 2
    assert store.date_count == 2
    assert store.rank_output_cols == (
        "market_rank",
        "market_pct_rank",
        "market_rank_count",
    )
    assert store.aggregate_output_cols == ("market_up_ratio",)

    aaa = store.frames_by_stock["AAA.SZ"]
    bbb = store.frames_by_stock["BBB.SZ"]
    assert aaa["market_rank"].tolist() == [2, 1]
    assert bbb["market_rank"].tolist() == [1, 2]
    assert aaa["market_pct_rank"].tolist() == [1.0, 0.5]
    assert bbb["market_rank_count"].tolist() == [2, 2]
    assert aaa["market_up_ratio"].tolist() == [0.5, 1.0]
    assert bbb["market_up_ratio"].tolist() == [0.5, 1.0]


def test_attach_market_rank_columns_preserves_panel_order_and_replaces_values() -> None:
    store = build_market_rank_store_from_feature_panel(
        feature_panel=_feature_panel(),
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        spec=_spec(),
    )
    panel = pd.DataFrame(
        {
            "trade_date": ["2024-01-03", "2024-01-02", "2024-01-03", "2024-01-02"],
            "stock_code": ["BBB.SZ", "AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "open": [1.0, 2.0, 3.0, 4.0],
            "score": [999.0, 999.0, 999.0, 999.0],
        }
    )

    merged = attach_market_rank_columns_to_panel(panel, rank_store=store)

    assert list(zip(merged["stock_code"], merged["trade_date"].dt.strftime("%Y%m%d"))) == [
        ("BBB.SZ", "20240103"),
        ("AAA.SZ", "20240102"),
        ("AAA.SZ", "20240103"),
        ("BBB.SZ", "20240102"),
    ]
    assert merged["open"].tolist() == [1.0, 2.0, 3.0, 4.0]
    assert merged["score"].tolist() == [15.0, 10.0, 30.0, 20.0]
    assert merged["market_rank"].tolist() == [2, 2, 1, 1]
    assert merged["sector"].tolist() == ["finance", "tech", "tech", "finance"]


def test_build_market_rank_store_filters_to_requested_universe() -> None:
    store = build_market_rank_store_from_feature_panel(
        feature_panel=_feature_panel(),
        stock_code_list=[" aaa.sz "],
        spec=_spec(),
    )

    assert store is not None
    assert set(store.frames_by_stock) == {"AAA.SZ"}
    assert store.frames_by_stock["AAA.SZ"]["market_rank"].tolist() == [1, 1]
    assert store.frames_by_stock["AAA.SZ"]["market_up_ratio"].tolist() == [1.0, 1.0]


def test_build_market_rank_store_rejects_missing_source_column() -> None:
    with pytest.raises(DataValidationError, match="缺少市场特征列"):
        build_market_rank_store_from_feature_panel(
            feature_panel=_feature_panel().drop(columns=["score"]),
            stock_code_list=["AAA.SZ", "BBB.SZ"],
            spec=_spec(),
        )


def test_build_market_rank_store_rejects_duplicate_keys() -> None:
    duplicate_panel = pd.concat(
        [_feature_panel(), _feature_panel().iloc[[0]]],
        ignore_index=True,
    )

    with pytest.raises(DataValidationError, match="duplicate keys"):
        build_market_rank_store_from_feature_panel(
            feature_panel=duplicate_panel,
            stock_code_list=["AAA.SZ", "BBB.SZ"],
            spec=_spec(),
        )


def test_build_market_rank_store_skips_disabled_contract() -> None:
    assert (
        build_market_rank_store_from_feature_panel(
            feature_panel=_feature_panel(),
            stock_code_list=["AAA.SZ", "BBB.SZ"],
            spec=_spec(enabled=False),
        )
        is None
    )
