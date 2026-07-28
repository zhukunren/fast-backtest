from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.context import create_backtest_context
from backtest.engine_batch import (
    run_backtest_all_stocks,
)
from backtest.engine_batch_support import (
    _build_batch_plan,
)
from core.exceptions import ConfigurationError, DataSourceError
from backtest.engine_one_stock_data import _read_price_df
from backtest.engine_one_stock_data import _read_cached_price_frame
from backtest.engine_one_stock_data import _slice_mapping_price_cache_frame
from core.caching.shared_price_cache import SharedPriceFrameCache
from data.market_panel import PanelPreloadResult
from strategies.api import (
    AdvancedStrategySpec,
    AuxiliaryDataSpec,
    CrossSectionTransformSpec,
    ReferenceSeriesSpec,
    StrategyDataInputs,
)
from tests_support.batch_session_cache_support import (
    _make_cfg,
    _make_market_rank_spec,
    _make_policy,
    _make_spec,
)


def _descriptor(strategy) -> SimpleNamespace:
    return SimpleNamespace(
        strategy=strategy,
        advanced=AdvancedStrategySpec(),
        requirements=SimpleNamespace(requires_full_panel=False),
    )


def test_read_price_df_uses_price_cache_slice_without_mysql():
    cached_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["AAA.SZ"] * 5,
            "open": [1, 2, 3, 4, 5],
            "high": [1, 2, 3, 4, 5],
            "low": [1, 2, 3, 4, 5],
            "close": [1, 2, 3, 4, 5],
            "volume": [10, 10, 10, 10, 10],
        }
    )

    with patch("backtest.engine_one_stock_data.read_ohlcv_from_mysql", side_effect=AssertionError("should not hit mysql")):
        df, _elapsed = _read_price_df(
            stock_code="AAA.SZ",
            start_time_read="20240102",
            end_time_read="20240104",
            price_cache={"AAA.SZ": cached_df},
        )

    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103", "20240104"]
    assert df["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ", "AAA.SZ"]


def test_slice_mapping_price_cache_frame_filters_inclusive_window_and_resets_index() -> None:
    cached_df = pd.DataFrame(
        {
            "trade_date": ["2024-01-01 15:00:00", "2024-01-02 09:35:00", "2024-01-04 00:00:00"],
            "close": [1.0, 2.0, 4.0],
        },
        index=[9, 3, 7],
    )

    out = _slice_mapping_price_cache_frame(
        cached_df,
        stock_code="AAA.SZ",
        start_time_read="20240102",
        end_time_read="20240104",
    )

    assert out["trade_date"].tolist() == ["2024-01-02 09:35:00", "2024-01-04 00:00:00"]
    assert out["close"].tolist() == [2.0, 4.0]
    assert isinstance(out.index, pd.RangeIndex)


def test_read_cached_price_frame_normalizes_slice_cache_lookup_key() -> None:
    calls: list[tuple[str, str, str]] = []

    class _FakeSliceCache:
        def slice_df(self, stock_code, start_date, end_date):
            calls.append((stock_code, start_date, end_date))
            return pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                    "close": [2.0, 3.0],
                },
                index=[5, 6],
            )

    out = _read_cached_price_frame(
        price_cache=_FakeSliceCache(),
        stock_code=" AAA.SZ ",
        start_time_read="20240102",
        end_time_read="20240103",
    )

    assert calls == [("AAA.SZ", "20240102", "20240103")]
    assert out is not None
    assert out["close"].tolist() == [2.0, 3.0]
    assert isinstance(out.index, pd.RangeIndex)


def test_read_price_df_retries_index_source_for_probable_index_code():
    calls: list[tuple[str, str]] = []
    index_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["000300.SH", "000300.SH"],
            "open": [10.0, 10.5],
            "high": [10.2, 10.7],
            "low": [9.8, 10.3],
            "close": [10.1, 10.6],
            "volume": [1000.0, 1200.0],
        }
    )

    def _fake_read(symbol_code, symbol_type, start_date=None, end_date=None, cfg=None):
        calls.append((symbol_code, symbol_type))
        if symbol_type == "stock":
            raise FileNotFoundError("stock_data missing")
        return index_df

    with patch("backtest.engine_one_stock_data.read_ohlcv_from_mysql", side_effect=_fake_read):
        df, _elapsed = _read_price_df(
            stock_code="000300.SH",
            start_time_read="20240102",
            end_time_read="20240103",
        )

    assert calls == [("000300.SH", "stock"), ("000300.SH", "index")]
    assert df["stock_code"].tolist() == ["000300.SH", "000300.SH"]


def test_run_backtest_all_stocks_uses_ctx_cache_and_stock_list():
    cfg = _make_cfg()
    price_cache = {
        "AAA.SZ": pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "close": [1.0]}),
        "BBB.SZ": pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "close": [2.0]}),
    }
    seen: list[tuple[str, object]] = []

    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=price_cache,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
    )

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        seen.append((stock_code, kwargs.get("price_cache")))
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    with patch("backtest.engine_batch.resolve_backtest_stock_codes", side_effect=AssertionError("should use ctx stock list")):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            results = run_backtest_all_stocks(
                "20240101",
                "20240131",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ", "BBB.SZ"]
    assert [row[0] for row in seen] == ["AAA.SZ", "BBB.SZ"]
    assert seen[0][1] is seen[1][1]
    seen_cache = seen[0][1]
    assert seen_cache is not price_cache
    assert hasattr(seen_cache, "slice_df")
    sliced = seen_cache.slice_df("AAA.SZ", "20240102", "20240102")
    assert sliced is not None
    assert sliced["close"].tolist() == [1.0]


def test_run_backtest_all_stocks_uses_panel_preload_when_enabled(monkeypatch):
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 1
    panel_cache = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "stock_code": ["AAA.SZ"],
                "open": [1.0],
                "high": [1.0],
                "low": [1.0],
                "close": [10.0],
                "volume": [100.0],
                "volume_rank_pct": [0.5],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "stock_code": ["BBB.SZ"],
                "open": [1.0],
                "high": [1.0],
                "low": [1.0],
                "close": [20.0],
                "volume": [200.0],
                "volume_rank_pct": [1.0],
            }
        ),
    }
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel.assign(panel_feature=1.0))
    descriptor = _descriptor(strategy)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
        strategy_descriptor=descriptor,
    )
    seen: list[object] = []

    def _fake_preload(stock_codes, **kwargs):
        assert list(stock_codes) == ["AAA.SZ", "BBB.SZ"]
        assert kwargs["split_frames"] is False
        assert "strategy_descriptor" not in kwargs
        assert "strategy_data_inputs" not in kwargs
        return PanelPreloadResult(
            panel=pd.concat(panel_cache.values(), ignore_index=True),
            frames_by_stock={},
        )

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        seen.append(kwargs.get("price_cache"))
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            results = run_backtest_all_stocks(
                "20240102",
                "20240102",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ", "BBB.SZ"]
    assert seen[0] is seen[1]
    sliced = seen[0].slice_df("AAA.SZ", "20240102", "20240102")
    assert sliced["volume_rank_pct"].tolist() == [0.5]


def test_run_backtest_all_stocks_filters_panel_missing_codes_before_parallel_plan(monkeypatch):
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 4
    panel_cache = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "stock_code": ["AAA.SZ"],
                "open": [1.0],
                "high": [1.0],
                "low": [1.0],
                "close": [10.0],
                "volume": [100.0],
            }
        )
    }
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "MISSING.SZ"),
        strategy=SimpleNamespace(),
    )
    plan_inputs: list[list[str]] = []

    def _fake_preload(stock_codes, **kwargs):
        assert list(stock_codes) == ["AAA.SZ", "MISSING.SZ"]
        return PanelPreloadResult(panel=panel_cache["AAA.SZ"], frames_by_stock=panel_cache)

    def _fake_build_batch_plan(*, stock_code_list, n_jobs, batch_size, backend_mode, price_cache):
        plan_inputs.append(list(stock_code_list))
        return _build_batch_plan(
            stock_code_list=stock_code_list,
            n_jobs=1,
            batch_size=batch_size,
            backend_mode="serial",
            price_cache=price_cache,
        )

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch("backtest.engine_batch._build_batch_plan", side_effect=_fake_build_batch_plan):
            with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
                results = run_backtest_all_stocks(
                    "20240102",
                    "20240102",
                    trade_func=lambda df: df,
                    execution_policy=ctx.execution_policy,
                    compute_metrics_override=False,
                    ctx=ctx,
                )

    assert plan_inputs == [["AAA.SZ"]]
    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ"]


def test_run_backtest_all_stocks_panel_preload_uses_shared_cache_when_parallel(monkeypatch):
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 4
    panel_cache = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.1],
                "high": [1.2, 1.3],
                "low": [0.9, 1.0],
                "close": [10.0, 11.0],
                "volume": [100.0, 120.0],
                "factor": [0.5, 0.6],
            }
        )
    }
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ",),
        strategy=SimpleNamespace(),
    )
    seen_plan_caches: list[object] = []
    seen_worker_cache: list[object] = []

    def _fake_preload(stock_codes, **kwargs):
        return PanelPreloadResult(panel=panel_cache["AAA.SZ"], frames_by_stock=panel_cache)

    def _fake_build_batch_plan(*, stock_code_list, n_jobs, batch_size, backend_mode, price_cache):
        seen_plan_caches.append(price_cache)
        return _build_batch_plan(
            stock_code_list=stock_code_list,
            n_jobs=1,
            batch_size=batch_size,
            backend_mode="serial",
            price_cache=price_cache,
        )

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        cache = kwargs.get("price_cache")
        seen_worker_cache.append(cache)
        frame = cache.slice_df(stock_code, "20240102", "20240103")
        assert frame["factor"].tolist() == [0.5, 0.6]
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.delenv("PRICE_PANEL_SHARED_CACHE", raising=False)
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch("backtest.engine_batch._build_batch_plan", side_effect=_fake_build_batch_plan):
            with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
                results = run_backtest_all_stocks(
                    "20240102",
                    "20240103",
                    trade_func=lambda df: df,
                    execution_policy=ctx.execution_policy,
                    compute_metrics_override=False,
                    ctx=ctx,
                )

    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ"]
    assert getattr(seen_plan_caches[-1], "worker_shared_proxy_enabled", False) is True
    assert getattr(seen_plan_caches[-1], "requires_thread_backend", True) is False
    assert seen_worker_cache and seen_worker_cache[0] is seen_plan_caches[-1]


def test_run_backtest_all_stocks_panel_preload_passes_price_columns(monkeypatch):
    cfg = _make_cfg()
    spec = _make_spec()
    spec.price_columns = ("amount", "turnover_rate")
    panel_cache = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "stock_code": ["AAA.SZ"],
                "open": [1.0],
                "high": [1.0],
                "low": [1.0],
                "close": [10.0],
                "volume": [100.0],
                "amount": [1000.0],
                "turnover_rate": [1.5],
            }
        )
    }
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ",),
        strategy=SimpleNamespace(),
    )
    seen_columns: list[tuple[str, ...]] = []

    def _fake_preload(stock_codes, **kwargs):
        seen_columns.append(tuple(kwargs.get("columns") or ()))
        return PanelPreloadResult(panel=panel_cache["AAA.SZ"], frames_by_stock=panel_cache)

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        frame = kwargs["price_cache"].slice_df(stock_code, "20240102", "20240102")
        assert frame["amount"].tolist() == [1000.0]
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            run_backtest_all_stocks(
                "20240102",
                "20240102",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert seen_columns == [("amount", "turnover_rate")]


def test_run_backtest_all_stocks_source_off_can_preload_shared_cache(monkeypatch):
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 4
    source_cache = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.1],
                "high": [1.2, 1.3],
                "low": [0.9, 1.0],
                "close": [10.0, 11.0],
                "volume": [100.0, 120.0],
            }
        )
    }
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ",),
        strategy=SimpleNamespace(),
    )
    seen_builder: list[tuple[tuple[str, ...], str, str]] = []
    seen_plan_caches: list[object] = []
    seen_worker_cache: list[object] = []

    def _fake_preload(stock_codes, **kwargs):
        seen_builder.append((tuple(stock_codes), kwargs["start_date"], kwargs["end_date"]))
        return SharedPriceFrameCache.from_frames(source_cache)

    def _fake_build_batch_plan(*, stock_code_list, n_jobs, batch_size, backend_mode, price_cache):
        seen_plan_caches.append(price_cache)
        return _build_batch_plan(
            stock_code_list=stock_code_list,
            n_jobs=1,
            batch_size=batch_size,
            backend_mode="serial",
            price_cache=price_cache,
        )

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        cache = kwargs.get("price_cache")
        seen_worker_cache.append(cache)
        frame = cache.slice_df(stock_code, "20240102", "20240103")
        assert frame["close"].tolist() == [10.0, 11.0]
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.delenv("PRICE_PANEL_SOURCE", raising=False)
    monkeypatch.setenv("SOURCE_OFF_PRELOAD", "1")
    with patch("data.shared_price_preload.build_shared_price_frame_cache_from_mysql", side_effect=_fake_preload):
        with patch("backtest.engine_batch._build_batch_plan", side_effect=_fake_build_batch_plan):
            with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
                results = run_backtest_all_stocks(
                    "20240102",
                    "20240103",
                    trade_func=lambda df: df,
                    execution_policy=ctx.execution_policy,
                    compute_metrics_override=False,
                    ctx=ctx,
                )

    assert seen_builder == [(("AAA.SZ",), "20240102", "20240103")]
    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ"]
    assert len(seen_plan_caches) == 1
    assert getattr(seen_plan_caches[0], "worker_shared_proxy_enabled", False) is True
    assert seen_worker_cache and seen_worker_cache[0] is seen_plan_caches[0]


def test_run_backtest_all_stocks_panel_signals_skips_per_stock_trade_function(monkeypatch):
    cfg = _make_cfg()
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
            "open": [1.0, 1.1, 2.0, 2.1],
            "high": [1.2, 1.3, 2.2, 2.3],
            "low": [0.9, 1.0, 1.9, 2.0],
            "close": [10.0, 11.0, 20.0, 21.0],
            "volume": [100.0, 120.0, 200.0, 220.0],
            "score": [1.0, 2.0, 3.0, 4.0],
        }
    )
    def _build_panel_signals(raw: pd.DataFrame) -> pd.DataFrame:
        out = raw.copy()
        out["direction"] = ""
        out.loc[(out["stock_code"] == "BBB.SZ") & (out["trade_date"] == pd.Timestamp("2024-01-02")), "direction"] = "buy"
        out.loc[(out["stock_code"] == "BBB.SZ") & (out["trade_date"] == pd.Timestamp("2024-01-03")), "direction"] = "sell"
        return out

    strategy = SimpleNamespace(build_panel_signals=_build_panel_signals)
    descriptor = _descriptor(strategy)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
        strategy_descriptor=descriptor,
    )

    def _fake_preload(stock_codes, **kwargs):
        assert kwargs["split_frames"] is False
        return PanelPreloadResult(panel=panel, frames_by_stock={})

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.delenv("PRICE_PANEL_USE_PANEL_SIGNAL_HOOK", raising=False)
    monkeypatch.setenv("PRICE_PANEL_USE_SIGNAL_HOOK", "1")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch(
            "backtest.engine_batch_worker.backtest_one_stock",
            side_effect=AssertionError("panel signal fast path should skip per-stock backtest"),
        ):
            result = run_backtest_all_stocks(
                "20240102",
                "20240103",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert [row["stock_code"] for row in result.summaries] == ["BBB.SZ"]
    assert sorted(result.signal_frames or {}) == ["BBB.SZ"]
    assert result.signal_frames["BBB.SZ"]["direction"].tolist() == ["buy"]
    assert result.price_frames["BBB.SZ"]["direction"].tolist() == ["buy", "sell"]
    assert result.signal_frames["BBB.SZ"]["score"].tolist() == [3.0]


@pytest.mark.parametrize("market_source", ["panel_features", "per_stock_hook"])
def test_run_backtest_all_stocks_panel_signals_receive_market_features_before_hook(
    monkeypatch,
    market_source,
):
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 1
    cfg.run.profile_timing = True
    raw_panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03", "2024-01-02", "2024-01-03"]
            ),
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
            "open": [10.0, 11.0, 20.0, 21.0],
            "high": [10.5, 11.5, 20.5, 21.5],
            "low": [9.5, 10.5, 19.5, 20.5],
            "close": [10.0, 11.0, 20.0, 21.0],
            "volume": [100.0, 110.0, 200.0, 210.0],
        }
    )
    phases: list[str] = []

    def _build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
        phases.append("panel_features")
        out = panel.copy()
        if market_source == "panel_features":
            out["score"] = out["close"]
        return out

    def _build_market_features(frame: pd.DataFrame) -> pd.DataFrame:
        if market_source == "panel_features":
            raise AssertionError("feature panel should avoid per-stock market feature hooks")
        phases.append(f"market_features:{frame['stock_code'].iloc[0]}")
        return frame.loc[:, ["trade_date", "stock_code"]].assign(score=frame["close"].to_numpy())

    def _build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
        phases.append("panel_signals")
        assert {"market_rank", "market_pct_rank", "market_rank_count"}.issubset(panel.columns)
        assert panel.loc[panel["stock_code"].eq("AAA.SZ"), "market_rank"].tolist() == [2, 2]
        assert panel.loc[panel["stock_code"].eq("BBB.SZ"), "market_rank"].tolist() == [1, 1]
        out = panel.copy()
        out["direction"] = ""
        out.loc[
            out["stock_code"].eq("BBB.SZ")
            & out["trade_date"].eq(pd.Timestamp("2024-01-02")),
            "direction",
        ] = "buy"
        out.loc[
            out["stock_code"].eq("BBB.SZ")
            & out["trade_date"].eq(pd.Timestamp("2024-01-03")),
            "direction",
        ] = "sell"
        return out

    strategy = SimpleNamespace(
        build_panel_features=_build_panel_features,
        build_market_features=_build_market_features,
        build_panel_signals=_build_panel_signals,
    )
    descriptor = _descriptor(strategy)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_market_rank_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
        strategy_descriptor=descriptor,
    )

    def _fake_preload(stock_codes, **kwargs):
        assert kwargs["split_frames"] is False
        assert "strategy_descriptor" not in kwargs
        return PanelPreloadResult(panel=raw_panel, frames_by_stock={})

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.setenv("PRICE_PANEL_USE_PANEL_SIGNAL_HOOK", "1")
    monkeypatch.delenv("PRICE_PANEL_USE_SIGNAL_HOOK", raising=False)
    monkeypatch.setenv("PRICE_PANEL_INJECT_MARKET_RANK", "0")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch(
            "backtest.engine_one_stock_data.read_ohlcv_from_mysql",
            side_effect=AssertionError("loaded panel must satisfy market feature preparation"),
        ):
            with patch(
                "backtest.engine_batch_worker.backtest_one_stock",
                side_effect=AssertionError("panel signal fast path should skip per-stock backtest"),
            ):
                result = run_backtest_all_stocks(
                    "20240102",
                    "20240103",
                    trade_func=lambda df: df,
                    execution_policy=ctx.execution_policy,
                    compute_metrics_override=False,
                    ctx=ctx,
                )

    assert phases[0] == "panel_features"
    assert phases[-1] == "panel_signals"
    if market_source == "panel_features":
        assert phases == ["panel_features", "panel_signals"]
    else:
        assert phases[1:-1] == ["market_features:AAA.SZ", "market_features:BBB.SZ"]
    assert [row["stock_code"] for row in result.summaries] == ["BBB.SZ"]
    assert result.signal_frames["BBB.SZ"]["market_rank"].tolist() == [1]
    assert "batch_panel_prepare_market_features" in (result.stage_timings_sec or {})


def test_panel_pipeline_applies_declared_inputs_features_and_cross_section_in_order(
    monkeypatch,
) -> None:
    cfg = _make_cfg()
    cfg.run.profile_timing = True
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-01-02", "2024-01-03", "2024-01-02", "2024-01-03"]
            ),
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
            "open": [10.0, 11.0, 20.0, 21.0],
            "high": [10.5, 11.5, 20.5, 21.5],
            "low": [9.5, 10.5, 19.5, 20.5],
            "close": [10.0, 11.0, 20.0, 21.0],
            "volume": [100.0, 110.0, 200.0, 210.0],
        }
    )
    advanced = AdvancedStrategySpec(
        auxiliary_data=(
            AuxiliaryDataSpec(
                dataset="fundamentals",
                fields=("roe",),
                available_at_output_col="fundamentals_available_at",
            ),
        ),
        reference_series=(
            ReferenceSeriesSpec(
                name="benchmark",
                symbol="000300.SH",
                fields=("close",),
                output_prefix="benchmark_",
            ),
        ),
        cross_section_transforms=(
            CrossSectionTransformSpec(
                source_col="candidate_score",
                output_col="candidate_rank",
                method="pct_rank",
                ascending=False,
            ),
        ),
    )
    phases: list[str] = []

    def _build_panel_features(raw: pd.DataFrame) -> pd.DataFrame:
        phases.append("panel_features")
        assert {"roe", "fundamentals_available_at", "benchmark_close"} <= set(raw.columns)
        assert raw["fundamentals_available_at"].le(raw["trade_date"]).all()
        out = raw.copy()
        out["candidate_score"] = out["roe"] + out["close"] / 100.0
        return out

    def _build_panel_signals(raw: pd.DataFrame) -> pd.DataFrame:
        phases.append("panel_signals")
        assert raw.loc[raw["stock_code"].eq("AAA.SZ"), "candidate_rank"].tolist() == [1.0, 1.0]
        assert raw.loc[raw["stock_code"].eq("BBB.SZ"), "candidate_rank"].tolist() == [0.5, 0.5]
        out = raw.copy()
        out["direction"] = ""
        best = out["candidate_rank"].eq(0.5)
        out.loc[best & out["trade_date"].eq(pd.Timestamp("2024-01-02")), "direction"] = "buy"
        out.loc[best & out["trade_date"].eq(pd.Timestamp("2024-01-03")), "direction"] = "sell"
        return out

    strategy = SimpleNamespace(
        build_panel_features=_build_panel_features,
        build_panel_signals=_build_panel_signals,
    )
    descriptor = SimpleNamespace(
        strategy=strategy,
        advanced=advanced,
        requirements=SimpleNamespace(requires_full_panel=True),
    )
    data_inputs = StrategyDataInputs(
        auxiliary={
            "fundamentals": pd.DataFrame(
                {
                    "stock_code": ["AAA.SZ", "BBB.SZ"],
                    "available_at": pd.to_datetime(["2024-01-01", "2024-01-01"]),
                    "roe": [1.0, 2.0],
                }
            )
        },
        references={
            "000300.SH": pd.DataFrame(
                {
                    "symbol": ["000300.SH"],
                    "trade_date": pd.to_datetime(["2024-01-01"]),
                    "close": [100.0],
                }
            )
        },
    )
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
        strategy_descriptor=descriptor,
        strategy_data_inputs=data_inputs,
    )

    def _fake_preload(stock_codes, **kwargs):
        assert kwargs["split_frames"] is False
        assert "strategy_descriptor" not in kwargs
        assert "strategy_data_inputs" not in kwargs
        return PanelPreloadResult(panel=panel, frames_by_stock={})

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.setenv("PRICE_PANEL_USE_PANEL_SIGNAL_HOOK", "1")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        result = run_backtest_all_stocks(
            "20240102",
            "20240103",
            trade_func=lambda frame: frame,
            execution_policy=ctx.execution_policy,
            compute_metrics_override=False,
            ctx=ctx,
        )

    assert phases == ["panel_features", "panel_signals"]
    assert [row["stock_code"] for row in result.summaries] == ["BBB.SZ"]
    assert result.signal_frames["BBB.SZ"]["candidate_rank"].tolist() == [0.5]
    assert {
        "batch_panel_apply_declared_data_inputs",
        "batch_panel_build_features",
        "batch_panel_cross_section_transforms",
        "batch_panel_build_signals",
    } <= set(result.stage_timings_sec or {})


def test_run_backtest_all_stocks_panel_signals_require_enabled_hook(monkeypatch):
    cfg = _make_cfg()
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
            "open": [1.0],
            "high": [1.2],
            "low": [0.9],
            "close": [10.0],
            "volume": [100.0],
            "score": [1.0],
        }
    )
    def _unexpected_build_panel_signals(raw: pd.DataFrame) -> pd.DataFrame:
        raise AssertionError("build_panel_signals should require panel signal hook to be enabled")

    strategy = SimpleNamespace(build_panel_signals=_unexpected_build_panel_signals)
    descriptor = _descriptor(strategy)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ",),
        strategy=strategy,
        strategy_descriptor=descriptor,
    )
    seen: list[str] = []

    def _fake_preload(stock_codes, **kwargs):
        assert kwargs["split_frames"] is False
        return PanelPreloadResult(panel=panel, frames_by_stock={})

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        seen.append(stock_code)
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.delenv("PRICE_PANEL_USE_PANEL_SIGNAL_HOOK", raising=False)
    monkeypatch.delenv("PRICE_PANEL_USE_SIGNAL_HOOK", raising=False)
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            with pytest.raises(ConfigurationError, match="panel.use_signal_hook is false"):
                run_backtest_all_stocks(
                    "20240102",
                    "20240102",
                    trade_func=lambda df: df,
                    execution_policy=ctx.execution_policy,
                    compute_metrics_override=False,
                    ctx=ctx,
                )

    assert seen == []


def test_run_backtest_all_stocks_auto_reads_parquet_panel_signals(tmp_path, monkeypatch):
    cfg = _make_cfg()
    cfg.panel = SimpleNamespace(
        source="auto",
        table="stock_daily_all",
        path=str(tmp_path / "stock_daily"),
        batch_codes=0,
        read_workers=1,
        inject_market_rank=False,
        use_signal_hook=True,
    )
    panel_path = tmp_path / "stock_daily"
    year_dir = panel_path / "year=2024"
    year_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [1.0, 1.1],
            "high": [1.2, 1.3],
            "low": [0.9, 1.0],
            "close": [10.0, 11.0],
            "volume": [100.0, 120.0],
            "score": [3.0, 1.0],
        }
    ).to_parquet(year_dir / "part-00000.parquet", index=False)
    (tmp_path / "stock_daily.manifest.json").write_text(
        json.dumps(
            {
                "rows": 2,
                "stocks": 1,
                "min_trade_date": "2024-01-02",
                "max_trade_date": "2024-01-03",
                "duplicate_keys": 0,
                "columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "score", "year"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def _build_panel_signals(raw: pd.DataFrame) -> pd.DataFrame:
        out = raw.copy()
        out["direction"] = ""
        out.loc[out["trade_date"].eq(pd.Timestamp("2024-01-02")), "direction"] = "buy"
        out.loc[out["trade_date"].eq(pd.Timestamp("2024-01-03")), "direction"] = "sell"
        return out

    strategy = SimpleNamespace(build_panel_signals=_build_panel_signals)
    descriptor = _descriptor(strategy)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ",),
        strategy=strategy,
        strategy_descriptor=descriptor,
    )

    monkeypatch.delenv("PRICE_PANEL_SOURCE", raising=False)
    with patch(
        "backtest.engine_batch_worker.backtest_one_stock",
        side_effect=AssertionError("panel signal fast path should skip per-stock backtest"),
    ):
        result = run_backtest_all_stocks(
            "20240102",
            "20240103",
            trade_func=lambda df: df,
            execution_policy=ctx.execution_policy,
            compute_metrics_override=False,
            ctx=ctx,
        )

    assert [row["stock_code"] for row in result.summaries] == ["AAA.SZ"]
    assert result.signal_frames["AAA.SZ"]["direction"].tolist() == ["buy"]
    assert result.price_frames["AAA.SZ"]["direction"].tolist() == ["buy", "sell"]


def test_run_backtest_all_stocks_panel_preload_features_reach_trade_function(monkeypatch):
    cfg = _make_cfg()
    raw_panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "open": [1.0, 1.0],
            "high": [1.0, 1.0],
            "low": [1.0, 1.0],
            "close": [10.0, 20.0],
            "volume": [100.0, 300.0],
        }
    )

    def _build_panel_features(panel):
        out = panel.copy()
        out["volume_rank_pct"] = out.groupby("trade_date")["volume"].rank(
            ascending=False,
            pct=True,
            method="min",
        )
        return out

    strategy = SimpleNamespace(build_panel_features=_build_panel_features)
    descriptor = _descriptor(strategy)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
        strategy_descriptor=descriptor,
    )
    seen: dict[str, list[float]] = {}

    def _fake_preload(stock_codes, **kwargs):
        assert kwargs["split_frames"] is False
        assert "strategy_descriptor" not in kwargs
        return PanelPreloadResult(panel=raw_panel, frames_by_stock={})

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        frame = kwargs["price_cache"].slice_df(stock_code, "20240102", "20240102")
        seen[stock_code] = frame["volume_rank_pct"].tolist()
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            run_backtest_all_stocks(
                "20240102",
                "20240102",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert seen == {"AAA.SZ": [1.0], "BBB.SZ": [0.5]}


def test_run_backtest_all_stocks_market_rank_uses_panel_feature_source(monkeypatch):
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 1
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "open": [1.0, 1.0],
            "high": [1.0, 1.0],
            "low": [1.0, 1.0],
            "close": [10.0, 20.0],
            "volume": [100.0, 200.0],
            "score": [10.0, 20.0],
        }
    )
    frames = {
        code: group.reset_index(drop=True)
        for code, group in panel.groupby("stock_code", sort=False)
    }

    def _unexpected_build_market_features(df):
        raise AssertionError("panel feature source should avoid per-stock build_market_features")

    strategy = SimpleNamespace(build_market_features=_unexpected_build_market_features)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_market_rank_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
    )
    seen: dict[str, object] = {}

    def _fake_preload(stock_codes, **kwargs):
        assert list(stock_codes) == ["AAA.SZ", "BBB.SZ"]
        return PanelPreloadResult(panel=panel, frames_by_stock=frames)

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        store = kwargs.get("market_rank_store")
        seen[stock_code] = store.get(stock_code)["market_rank"].tolist()
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            run_backtest_all_stocks(
                "20240102",
                "20240102",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert seen == {"AAA.SZ": [2], "BBB.SZ": [1]}


def test_run_backtest_all_stocks_can_inject_panel_rank_when_enabled(monkeypatch):
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 1
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "open": [1.0, 1.0],
            "high": [1.0, 1.0],
            "low": [1.0, 1.0],
            "close": [10.0, 20.0],
            "volume": [100.0, 200.0],
            "score": [10.0, 20.0],
        }
    )
    frames = {
        code: group.reset_index(drop=True)
        for code, group in panel.groupby("stock_code", sort=False)
    }
    strategy = SimpleNamespace(
        build_market_features=lambda df: (_ for _ in ()).throw(
            AssertionError("panel feature source should avoid per-stock build_market_features")
        )
    )
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_market_rank_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
    )
    seen: dict[str, object] = {}

    def _fake_preload(stock_codes, **kwargs):
        return PanelPreloadResult(panel=panel, frames_by_stock=frames)

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        assert kwargs.get("market_rank_store") is None
        frame = kwargs["price_cache"].slice_df(stock_code, "20240102", "20240102")
        seen[stock_code] = frame["market_rank"].tolist()
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.setenv("PRICE_PANEL_INJECT_MARKET_RANK", "1")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            run_backtest_all_stocks(
                "20240102",
                "20240102",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert seen == {"AAA.SZ": [2], "BBB.SZ": [1]}


def test_run_backtest_all_stocks_panel_auto_falls_back_on_failure(monkeypatch):
    cfg = _make_cfg()
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ",),
    )
    seen: list[object] = []

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        seen.append(kwargs.get("price_cache"))
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "auto")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=DataSourceError("panel unavailable")):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            results = run_backtest_all_stocks(
                "20240102",
                "20240102",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ"]
    assert seen == [None]


def test_run_backtest_all_stocks_panel_auto_does_not_swallow_unexpected_errors(monkeypatch):
    cfg = _make_cfg()
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ",),
    )

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "auto")
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=RuntimeError("bug")):
        with pytest.raises(RuntimeError, match="bug"):
            run_backtest_all_stocks(
                "20240102",
                "20240102",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

