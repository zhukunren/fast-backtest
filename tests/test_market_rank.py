from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.market_rank import (
    attach_market_rank_columns,
    attach_market_rank_columns_to_panel,
    build_market_rank_store,
    build_market_rank_store_from_feature_panel,
)
from core.exceptions import StrategyError


def _price_frame(code: str, closes: list[float]) -> pd.DataFrame:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"][: len(closes)])
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": [code] * len(closes),
            "open": closes,
            "high": closes,
            "low": closes,
            "close": closes,
            "volume": [100.0] * len(closes),
        }
    )


def _make_spec(
    *,
    feature_col: str = "score",
    rank_col: str = "market_rank",
    pct_col: str = "market_pct_rank",
    count_col: str = "market_rank_count",
    ascending: bool = False,
    passthrough_cols: tuple[str, ...] = (),
) -> SimpleNamespace:
    return SimpleNamespace(
        use_market_features=True,
        market_rank_specs=(
            SimpleNamespace(
                feature_col=feature_col,
                rank_col=rank_col,
                pct_col=pct_col,
                count_col=count_col,
                ascending=ascending,
            ),
        ),
        market_feature_passthrough_cols=passthrough_cols,
    )


def _make_multi_spec() -> SimpleNamespace:
    return SimpleNamespace(
        use_market_features=True,
        market_rank_specs=(
            SimpleNamespace(
                feature_col="momentum",
                rank_col="momentum_rank",
                pct_col="momentum_pct_rank",
                count_col="momentum_rank_count",
                ascending=False,
            ),
            SimpleNamespace(
                feature_col="volatility",
                rank_col="low_vol_rank",
                pct_col="low_vol_pct_rank",
                count_col="low_vol_rank_count",
                ascending=True,
            ),
        ),
        market_feature_passthrough_cols=("quality",),
    )


def _make_aggregate_spec() -> SimpleNamespace:
    return SimpleNamespace(
        use_market_features=True,
        market_rank_specs=(),
        market_aggregate_specs=(
            SimpleNamespace(source_col="mf_is_up", output_col="market_pos_ratio", agg="mean"),
            SimpleNamespace(source_col="mf_ret5", output_col="market_median_ret5", agg="median"),
            SimpleNamespace(source_col="mf_is_up", output_col="market_up_count", agg="count"),
        ),
        market_feature_passthrough_cols=(),
    )


def test_build_market_rank_store_computes_daily_full_universe_rank() -> None:
    price_cache = {
        "AAA.SZ": _price_frame("AAA.SZ", [10.0, 20.0]),
        "BBB.SZ": _price_frame("BBB.SZ", [30.0, 15.0]),
    }
    spec = _make_spec()

    strategy = SimpleNamespace(
        build_market_features=lambda df: df.loc[:, ["trade_date", "stock_code", "close"]].rename(
            columns={"close": "score"}
        )
    )

    store = build_market_rank_store(
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        start_time_read="20240102",
        end_time_read="20240103",
        strategy=strategy,
        spec=spec,
        cfg=None,
        price_cache=price_cache,
    )

    assert store is not None
    aaa = store.get("AAA.SZ")
    bbb = store.get("BBB.SZ")
    assert aaa is not None
    assert bbb is not None
    assert aaa["market_rank"].tolist() == [2, 1]
    assert bbb["market_rank"].tolist() == [1, 2]
    assert aaa["market_rank_count"].tolist() == [2, 2]
    assert aaa["market_pct_rank"].tolist() == [1.0, 0.5]
    assert store.diagnostics["price_rows"] == 4
    assert store.diagnostics["rank_rows"] == 4
    assert store.diagnostics["stock_count"] == 2
    assert store.diagnostics["date_count"] == 2
    assert store.diagnostics["skipped_count"] == 0
    assert store.diagnostics["elapsed_sec"] >= 0.0
    assert store.diagnostics["build_feature_sec"] >= 0.0
    assert store.diagnostics["rank_sec"] >= 0.0
    assert store.diagnostics["split_sec"] >= 0.0
    assert store.diagnostics["n_jobs"] == 1


def test_build_market_rank_store_computes_multiple_rank_specs_independently() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                [
                    "2024-01-02",
                    "2024-01-02",
                    "2024-01-02",
                    "2024-01-03",
                    "2024-01-03",
                    "2024-01-03",
                ]
            ),
            "stock_code": ["AAA.SZ", "BBB.SZ", "CCC.SZ", "AAA.SZ", "BBB.SZ", "CCC.SZ"],
            "momentum": [0.10, 0.30, 0.20, 0.40, 0.10, 0.20],
            "volatility": [0.30, 0.10, 0.20, 0.20, None, 0.10],
            "quality": [1.0, 2.0, 3.0, 1.5, 2.5, 3.5],
        }
    )

    store = build_market_rank_store_from_feature_panel(
        feature_panel=panel,
        stock_code_list=["AAA.SZ", "BBB.SZ", "CCC.SZ"],
        spec=_make_multi_spec(),
    )

    assert store is not None
    aaa = store.get("AAA.SZ")
    bbb = store.get("BBB.SZ")
    ccc = store.get("CCC.SZ")
    assert aaa is not None
    assert bbb is not None
    assert ccc is not None
    assert aaa["momentum_rank"].tolist() == [3, 1]
    assert bbb["momentum_rank"].tolist() == [1, 3]
    assert ccc["momentum_rank"].tolist() == [2, 2]
    assert aaa["low_vol_rank"].tolist() == [3, 2]
    assert bbb["low_vol_rank"].iloc[0] == 1
    assert pd.isna(bbb["low_vol_rank"].iloc[1])
    assert ccc["low_vol_rank"].tolist() == [2, 1]
    assert aaa["momentum_rank_count"].tolist() == [3, 3]
    assert aaa["low_vol_rank_count"].tolist() == [3, 2]
    assert aaa["quality"].tolist() == [1.0, 1.5]


def test_build_market_rank_store_from_feature_panel_computes_market_aggregates() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02", "2024-01-03", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ", "BBB.SZ"],
            "mf_is_up": [1.0, 0.0, 1.0, 1.0],
            "mf_ret5": [0.10, 0.20, 0.30, None],
        }
    )

    store = build_market_rank_store_from_feature_panel(
        feature_panel=panel,
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        spec=_make_aggregate_spec(),
    )

    assert store is not None
    aaa = store.get("AAA.SZ")
    bbb = store.get("BBB.SZ")
    assert aaa is not None
    assert bbb is not None
    assert store.rank_specs == ()
    assert store.aggregate_source_cols == ("mf_is_up", "mf_ret5")
    assert store.aggregate_output_cols == ("market_pos_ratio", "market_median_ret5", "market_up_count")
    assert aaa["market_pos_ratio"].tolist() == [0.5, 1.0]
    assert bbb["market_pos_ratio"].tolist() == [0.5, 1.0]
    assert aaa["market_median_ret5"].tolist() == pytest.approx([0.15, 0.30])
    assert aaa["market_up_count"].tolist() == [2, 2]

    out = attach_market_rank_columns(
        _price_frame("AAA.SZ", [10.0, 20.0]),
        stock_code="AAA.SZ",
        rank_store=store,
    )

    assert "market_pos_ratio" in out.columns
    assert out["market_pos_ratio"].tolist() == [0.5, 1.0]
    assert out["market_median_ret5"].tolist() == pytest.approx([0.15, 0.30])


def test_build_market_rank_store_computes_market_aggregates_from_per_stock_features() -> None:
    price_cache = {
        "AAA.SZ": _price_frame("AAA.SZ", [10.0, 20.0]),
        "BBB.SZ": _price_frame("BBB.SZ", [30.0, 15.0]),
    }
    strategy = SimpleNamespace(
        build_market_features=lambda df: pd.DataFrame(
            {
                "trade_date": df["trade_date"],
                "stock_code": df["stock_code"],
                "mf_is_up": (df["close"] >= 20.0).astype(float),
                "mf_ret5": df["close"] / 100.0,
            }
        )
    )

    store = build_market_rank_store(
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        start_time_read="20240102",
        end_time_read="20240103",
        strategy=strategy,
        spec=_make_aggregate_spec(),
        cfg=None,
        price_cache=price_cache,
    )

    assert store is not None
    aaa = store.get("AAA.SZ")
    assert aaa is not None
    assert aaa["market_pos_ratio"].tolist() == [0.5, 0.5]
    assert aaa["market_median_ret5"].tolist() == pytest.approx([0.20, 0.175])
    assert store.diagnostics["aggregate_col_count"] == 3


def test_build_market_rank_store_parallel_feature_build_matches_serial(monkeypatch) -> None:
    price_cache = {
        "AAA.SZ": _price_frame("AAA.SZ", [10.0, 20.0]),
        "BBB.SZ": _price_frame("BBB.SZ", [30.0, 15.0]),
        "CCC.SZ": _price_frame("CCC.SZ", [25.0, 25.0]),
    }
    spec = _make_spec()

    strategy = SimpleNamespace(
        build_market_features=lambda df: pd.DataFrame(
            {
                "trade_date": df["trade_date"],
                "stock_code": df["stock_code"],
                "score": df["close"],
            }
        )
    )
    serial_cfg = SimpleNamespace(joblib=SimpleNamespace(n_jobs=1))
    parallel_cfg = SimpleNamespace(joblib=SimpleNamespace(n_jobs=2))

    monkeypatch.setenv("MARKET_RANK_N_JOBS", "1")
    serial = build_market_rank_store(
        stock_code_list=["CCC.SZ", "AAA.SZ", "BBB.SZ"],
        start_time_read="20240102",
        end_time_read="20240103",
        strategy=strategy,
        spec=spec,
        cfg=serial_cfg,
        price_cache=price_cache,
    )
    monkeypatch.setenv("MARKET_RANK_N_JOBS", "2")
    parallel = build_market_rank_store(
        stock_code_list=["CCC.SZ", "AAA.SZ", "BBB.SZ"],
        start_time_read="20240102",
        end_time_read="20240103",
        strategy=strategy,
        spec=spec,
        cfg=parallel_cfg,
        price_cache=price_cache,
    )

    assert parallel.diagnostics["n_jobs"] == 2
    for code in ["AAA.SZ", "BBB.SZ", "CCC.SZ"]:
        pd.testing.assert_frame_equal(serial.get(code), parallel.get(code))


def test_build_market_rank_store_injects_passthrough_feature_columns() -> None:
    price_cache = {
        "AAA.SZ": _price_frame("AAA.SZ", [10.0, 20.0]),
        "BBB.SZ": _price_frame("BBB.SZ", [30.0, 15.0]),
    }
    spec = _make_spec(passthrough_cols=("momentum",))

    strategy = SimpleNamespace(
        build_market_features=lambda df: pd.DataFrame(
            {
                "trade_date": df["trade_date"],
                "stock_code": df["stock_code"],
                "score": df["close"],
                "momentum": df["close"].pct_change().fillna(0.0),
            }
        )
    )

    store = build_market_rank_store(
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        start_time_read="20240102",
        end_time_read="20240103",
        strategy=strategy,
        spec=spec,
        cfg=None,
        price_cache=price_cache,
    )
    out = attach_market_rank_columns(price_cache["AAA.SZ"], stock_code="AAA.SZ", rank_store=store)

    assert store.passthrough_cols == ("momentum",)
    assert store.diagnostics["passthrough_col_count"] == 1
    assert "momentum" in out.columns
    assert out["momentum"].tolist() == [0.0, 1.0]


def test_build_market_rank_store_from_feature_panel_uses_existing_features() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02", "2024-01-03", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "BBB.SZ", "AAA.SZ", "BBB.SZ"],
            "score": [10.0, 30.0, 20.0, 15.0],
            "momentum": [0.1, 0.3, 0.2, 0.15],
        }
    )
    spec = _make_spec(passthrough_cols=("momentum",))

    store = build_market_rank_store_from_feature_panel(
        feature_panel=panel,
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        spec=spec,
    )

    assert store is not None
    assert store.diagnostics["source"] == "feature_panel"
    assert store.diagnostics["build_feature_sec"] == 0.0
    assert store.get("AAA.SZ")["market_rank"].tolist() == [2, 1]
    assert store.get("BBB.SZ")["market_rank"].tolist() == [1, 2]
    assert store.get("AAA.SZ")["momentum"].tolist() == [0.1, 0.2]


def test_attach_market_rank_columns_keeps_existing_passthrough_without_suffixes() -> None:
    price_cache = {
        "AAA.SZ": _price_frame("AAA.SZ", [10.0, 20.0]),
        "BBB.SZ": _price_frame("BBB.SZ", [30.0, 15.0]),
    }
    spec = _make_spec(passthrough_cols=("momentum",))

    strategy = SimpleNamespace(
        build_market_features=lambda df: pd.DataFrame(
            {
                "trade_date": df["trade_date"],
                "stock_code": df["stock_code"],
                "score": df["close"],
                "momentum": df["close"].pct_change().fillna(0.0),
            }
        )
    )

    store = build_market_rank_store(
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        start_time_read="20240102",
        end_time_read="20240103",
        strategy=strategy,
        spec=spec,
        cfg=None,
        price_cache=price_cache,
    )
    df = price_cache["AAA.SZ"].copy()
    df["momentum"] = [9.0, 10.0]

    out = attach_market_rank_columns(df, stock_code="AAA.SZ", rank_store=store)

    assert "momentum_x" not in out.columns
    assert "momentum_y" not in out.columns
    assert out["momentum"].tolist() == [9.0, 10.0]
    assert out["score"].tolist() == [10.0, 20.0]
    assert out["market_rank"].tolist() == [2, 1]


def test_attach_market_rank_columns_keeps_existing_feature_for_feature_panel_store() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "score": [10.0, 20.0],
        }
    )
    spec = _make_spec()
    store = build_market_rank_store_from_feature_panel(
        feature_panel=panel,
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        spec=spec,
    )
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
            "close": [1.0],
            "score": [999.0],
        }
    )

    out = attach_market_rank_columns(df, stock_code="AAA.SZ", rank_store=store)

    assert "score_x" not in out.columns
    assert "score_y" not in out.columns
    assert out["score"].tolist() == [999.0]
    assert out["market_rank"].tolist() == [2]


def test_attach_market_rank_columns_to_panel_injects_rank_once() -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "close": [10.0, 20.0],
            "score": [10.0, 20.0],
        }
    )
    spec = _make_spec()
    store = build_market_rank_store_from_feature_panel(
        feature_panel=panel,
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        spec=spec,
    )

    out = attach_market_rank_columns_to_panel(panel.assign(score=[999.0, 888.0]), rank_store=store)

    assert "score_x" not in out.columns
    assert "score_y" not in out.columns
    assert out["score"].tolist() == [999.0, 888.0]
    assert out["market_rank"].tolist() == [2, 1]
    assert out["market_rank_count"].tolist() == [2, 2]


def test_attach_market_rank_columns_preserves_existing_frame_order_and_columns() -> None:
    price_cache = {
        "AAA.SZ": _price_frame("AAA.SZ", [10.0, 20.0]),
        "BBB.SZ": _price_frame("BBB.SZ", [30.0, 15.0]),
    }
    spec = _make_spec()
    strategy = SimpleNamespace(
        build_market_features=lambda df: pd.DataFrame(
            {
                "trade_date": df["trade_date"],
                "stock_code": df["stock_code"],
                "score": df["close"],
            }
        )
    )
    store = build_market_rank_store(
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        start_time_read="20240102",
        end_time_read="20240103",
        strategy=strategy,
        spec=spec,
        cfg=None,
        price_cache=price_cache,
    )
    df = price_cache["AAA.SZ"].iloc[[1, 0]].copy()
    df["CustomFlag"] = ["later", "earlier"]

    out = attach_market_rank_columns(df, stock_code="AAA.SZ", rank_store=store)

    assert out["trade_date"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-03", "2024-01-02"]
    assert out["CustomFlag"].tolist() == ["later", "earlier"]
    assert out["market_rank"].tolist() == [1, 2]
    assert out["score"].tolist() == [20.0, 10.0]


def test_build_market_rank_store_rejects_missing_feature_column() -> None:
    spec = _make_spec()
    strategy = SimpleNamespace(build_market_features=lambda df: df.loc[:, ["trade_date", "stock_code"]])

    with pytest.raises(StrategyError, match="build_market_features 缺少 rank 源列"):
        build_market_rank_store(
            stock_code_list=["AAA.SZ"],
            start_time_read="20240102",
            end_time_read="20240103",
            strategy=strategy,
            spec=spec,
            cfg=None,
            price_cache={"AAA.SZ": _price_frame("AAA.SZ", [10.0, 20.0])},
        )
