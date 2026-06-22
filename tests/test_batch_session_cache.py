from __future__ import annotations

import json
import sys
import builtins
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import warnings

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import backtest.engine_batch_worker as engine_batch_worker_module
import config.app_config as app_config_module
from backtest.context import create_backtest_context
from backtest.engine_batch import (
    _WorkerSharedPriceCacheProxy,
    _build_loky_parallel_kwargs,
    _build_single_stock_run_kwargs,
    _build_parallel_worker_cfg,
    _ensure_batch_worker_runtime,
    _init_batch_worker,
    _run_parallel_results_with_fallback,
    _unique_warmup_shortfalls,
    _worker_df_cache_limit,
    run_backtest_all_stocks,
)
from backtest.engine_batch_collect import BatchResultAccumulator
from backtest.engine_batch_support import (
    BatchBackendPolicy,
    _build_batch_plan,
    _normalize_parallel_backend_name,
    adapt_batch_price_cache,
)
from core.exceptions import DataSourceError
from backtest.engine_one_stock_data import _read_price_df
from backtest.engine_one_stock_data import _read_cached_price_frame
from backtest.engine_one_stock_data import _slice_mapping_price_cache_frame
from config import get_config
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_risk_config, get_strategy_runtime_specs, get_strategy_spec
from core.caching.shared_price_cache import SharedPriceFrameCache
from data.market_panel import PanelPreloadResult
from tools.multi_strategy_backtest import (
    SummaryCsvWriter,
    StrategyResult,
    _build_strategy_cfg,
    _cleanup_output_root,
    _normalize_strategy_target,
    _parse_cli_options,
    _select_targets_in_dir,
    _select_targets,
    _suppress_strategy_module_warnings,
    _validate_batch_output_dir,
    run_one,
)


def _make_cfg():
    return SimpleNamespace(
        run=SimpleNamespace(fast_pipeline=True, quiet=True, compute_metrics=False),
        backtest=SimpleNamespace(offset_days=0, exclude_bj=False, exclude_st=False, universe_prefixes=()),
        tushare=SimpleNamespace(exchange="", trade_cal_start="", trade_cal_end=""),
        joblib=SimpleNamespace(n_jobs=1, batch_size="auto"),
        strategy=SimpleNamespace(module="strategy_library.builtin.breakout_20"),
        paths=SimpleNamespace(signal_data=str(ROOT / "_pytest_tmp" / "_tmp_batch_cache" / "signal_data")),
    )


def _make_policy():
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _make_spec():
    return SimpleNamespace(top_n=1, sort_spec=[("score", False)], portfolio_num_j=1, portfolio_num_i=1)


def _make_market_rank_spec():
    return SimpleNamespace(
        top_n=1,
        sort_spec=[("market_rank", True)],
        portfolio_num_j=1,
        portfolio_num_i=1,
        use_market_features=True,
        market_rank_specs=(
            SimpleNamespace(
                feature_col="score",
                rank_col="market_rank",
                pct_col="market_pct_rank",
                count_col="market_rank_count",
                ascending=False,
            ),
        ),
        market_feature_passthrough_cols=(),
    )


def _make_worker_runtime(
    *,
    params: dict[str, object] | None = None,
    shared_proxy: object | None = None,
    shared_proxy_key: tuple[tuple[str, str], ...] | None = None,
    strategy_key: tuple[str | None, str, str, int] | None = None,
):
    return engine_batch_worker_module.BatchWorkerRuntime(
        params=dict(params or {}),
        shared_proxy=shared_proxy,
        shared_proxy_key=shared_proxy_key,
        strategy_key=strategy_key,
    )


def _set_worker_runtime(
    *,
    params: dict[str, object] | None = None,
    shared_proxy: object | None = None,
    shared_proxy_key: tuple[tuple[str, str], ...] | None = None,
    strategy_key: tuple[str | None, str, str, int] | None = None,
) -> None:
    engine_batch_worker_module._set_worker_runtime(
        _make_worker_runtime(
            params=params,
            shared_proxy=shared_proxy,
            shared_proxy_key=shared_proxy_key,
            strategy_key=strategy_key,
        )
    )


def _worker_runtime():
    return engine_batch_worker_module._get_worker_runtime()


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
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
    )
    seen: list[object] = []

    def _fake_preload(stock_codes, **kwargs):
        assert list(stock_codes) == ["AAA.SZ", "BBB.SZ"]
        assert kwargs["strategy"] is strategy
        return PanelPreloadResult(panel=pd.concat(panel_cache.values(), ignore_index=True), frames_by_stock=panel_cache)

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

    assert plan_inputs[0] == ["AAA.SZ", "MISSING.SZ"]
    assert plan_inputs[-1] == ["AAA.SZ"]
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
    assert seen_plan_caches[0] is None
    assert getattr(seen_plan_caches[-1], "worker_shared_proxy_enabled", False) is True
    assert seen_worker_cache and seen_worker_cache[0] is seen_plan_caches[-1]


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
    frames = {code: group.reset_index(drop=True) for code, group in panel.groupby("stock_code", sort=False)}

    def _build_panel_signals(raw: pd.DataFrame) -> pd.DataFrame:
        out = raw.copy()
        out["direction"] = ""
        out.loc[(out["stock_code"] == "BBB.SZ") & (out["trade_date"] == pd.Timestamp("2024-01-02")), "direction"] = "buy"
        out.loc[(out["stock_code"] == "BBB.SZ") & (out["trade_date"] == pd.Timestamp("2024-01-03")), "direction"] = "sell"
        return out

    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=SimpleNamespace(build_panel_signals=_build_panel_signals),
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


def test_run_backtest_all_stocks_panel_signals_default_keeps_per_stock_trade_function(monkeypatch):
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
    frames = {"AAA.SZ": panel.copy()}

    def _unexpected_build_panel_signals(raw: pd.DataFrame) -> pd.DataFrame:
        raise AssertionError("build_panel_signals should require panel signal hook to be enabled")

    strategy = SimpleNamespace(build_panel_signals=_unexpected_build_panel_signals)
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ",),
        strategy=strategy,
    )
    seen: list[str] = []

    def _fake_preload(stock_codes, **kwargs):
        assert kwargs["split_frames"] is True
        return PanelPreloadResult(panel=panel, frames_by_stock=frames)

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        seen.append(stock_code)
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    monkeypatch.setenv("PRICE_PANEL_SOURCE", "summary_table")
    monkeypatch.delenv("PRICE_PANEL_USE_PANEL_SIGNAL_HOOK", raising=False)
    monkeypatch.delenv("PRICE_PANEL_USE_SIGNAL_HOOK", raising=False)
    with patch("backtest.engine_batch.preload_panel_ohlcv_result", side_effect=_fake_preload):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            result = run_backtest_all_stocks(
                "20240102",
                "20240102",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert seen == ["AAA.SZ"]
    assert [row["stock_code"] for row in result.summaries] == ["AAA.SZ"]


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

    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ",),
        strategy=SimpleNamespace(build_panel_signals=_build_panel_signals),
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
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=None,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
    )
    seen: dict[str, list[float]] = {}

    def _fake_preload(stock_codes, **kwargs):
        from data.market_panel import _build_panel_features_if_available, split_panel_by_stock

        enriched = _build_panel_features_if_available(raw_panel, strategy=kwargs["strategy"])
        return PanelPreloadResult(panel=enriched, frames_by_stock=split_panel_by_stock(enriched))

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


def test_run_backtest_all_stocks_precomputes_market_rank_and_passes_store():
    cfg = _make_cfg()
    price_cache = {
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
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "stock_code": ["BBB.SZ"],
                "open": [1.0],
                "high": [1.0],
                "low": [1.0],
                "close": [20.0],
                "volume": [100.0],
            }
        ),
    }
    strategy = SimpleNamespace(
        build_market_features=lambda df: pd.DataFrame(
            {
                "trade_date": df["trade_date"],
                "stock_code": df["stock_code"],
                "score": df["close"],
            }
        )
    )
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_market_rank_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=price_cache,
        stock_code_list=("AAA.SZ", "BBB.SZ"),
        strategy=strategy,
    )
    seen: list[tuple[str, object]] = []

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        seen.append((stock_code, kwargs.get("market_rank_store")))
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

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
    assert seen[0][1] is seen[1][1]
    store = seen[0][1]
    assert store.get("AAA.SZ")["market_rank"].tolist() == [2]
    assert store.get("BBB.SZ")["market_rank"].tolist() == [1]


def test_run_backtest_all_stocks_market_rank_preload_does_not_force_threading(monkeypatch):
    import backtest.engine_batch as engine_batch_module
    from backtest.results import BatchBacktestResult

    cfg = _make_cfg()
    cfg.joblib.n_jobs = 4
    shared_cache = SharedPriceFrameCache.from_frames(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SZ"],
                    "open": [1.0],
                    "high": [1.0],
                    "low": [1.0],
                    "close": [1.0],
                    "volume": [100.0],
                }
            ),
            "BBB.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["BBB.SZ"],
                    "open": [2.0],
                    "high": [2.0],
                    "low": [2.0],
                    "close": [2.0],
                    "volume": [100.0],
                }
            ),
        }
    )
    ctx = SimpleNamespace(
        cfg=cfg,
        spec=_make_market_rank_spec(),
        execution_policy=None,
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        price_cache=shared_cache,
        strategy=SimpleNamespace(
            build_market_features=lambda df: pd.DataFrame(
                {
                    "trade_date": df["trade_date"],
                    "stock_code": df["stock_code"],
                    "score": df["close"],
                }
            )
        ),
    )
    seen = {}

    def _fake_parallel_policy(*, stock_code_list, n_jobs, batch_size, backend_mode, price_cache):
        seen["price_cache"] = price_cache
        return SimpleNamespace(
            stock_code_list=tuple(stock_code_list),
            n_jobs=n_jobs,
            batch_size=batch_size,
            backend="loky",
            thread_guard_msg=None,
            should_run_serial=True,
            backend_policy=SimpleNamespace(
                backend="loky",
                is_serial=False,
                fallback_backends=(),
                fallback_guard_message=None,
            ),
        )

    monkeypatch.setattr(engine_batch_module, "_build_batch_plan", _fake_parallel_policy)
    monkeypatch.setattr(
        engine_batch_module,
        "_run_batch_single_stock",
        lambda *args, **kwargs: {"summary": {"stock_code": args[0], "stock_name": args[0]}},
    )

    try:
        result = run_backtest_all_stocks(
            "20240102",
            "20240131",
            lambda df: df,
            ctx=ctx,
        )
    finally:
        shared_cache.cleanup()

    assert isinstance(result, BatchBacktestResult)
    assert seen["price_cache"] is not None
    assert getattr(seen["price_cache"], "worker_shared_proxy_enabled", False) is True


def test_run_backtest_all_stocks_market_rank_uses_shared_cache_when_price_cache_missing(monkeypatch):
    import backtest.engine_batch as engine_batch_module
    from backtest.results import BatchBacktestResult

    cfg = _make_cfg()
    cfg.joblib.n_jobs = 4
    shared_cache = SharedPriceFrameCache.from_frames(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SZ"],
                    "open": [1.0],
                    "high": [1.0],
                    "low": [1.0],
                    "close": [1.0],
                    "volume": [100.0],
                }
            ),
            "BBB.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["BBB.SZ"],
                    "open": [2.0],
                    "high": [2.0],
                    "low": [2.0],
                    "close": [2.0],
                    "volume": [100.0],
                }
            ),
        }
    )
    seen = {}
    ctx = SimpleNamespace(
        cfg=cfg,
        spec=_make_market_rank_spec(),
        execution_policy=None,
        stock_code_list=["AAA.SZ", "BBB.SZ"],
        price_cache=None,
        strategy=SimpleNamespace(
            build_market_features=lambda df: pd.DataFrame(
                {
                    "trade_date": df["trade_date"],
                    "stock_code": df["stock_code"],
                    "score": df["close"],
                }
            )
        ),
    )

    monkeypatch.setattr(
        "data.shared_price_preload.build_shared_price_frame_cache_from_mysql",
        lambda *args, **kwargs: shared_cache,
    )

    def _fake_parallel_policy(*, stock_code_list, n_jobs, batch_size, backend_mode, price_cache):
        seen["price_cache"] = price_cache
        return SimpleNamespace(
            stock_code_list=tuple(stock_code_list),
            n_jobs=n_jobs,
            batch_size=batch_size,
            backend="loky",
            thread_guard_msg=None,
            should_run_serial=True,
            backend_policy=SimpleNamespace(
                backend="loky",
                is_serial=False,
                fallback_backends=(),
                fallback_guard_message=None,
            ),
        )

    monkeypatch.setattr(engine_batch_module, "_build_batch_plan", _fake_parallel_policy)
    monkeypatch.setattr(
        engine_batch_module,
        "_run_batch_single_stock",
        lambda *args, **kwargs: {"summary": {"stock_code": args[0], "stock_name": args[0]}},
    )

    try:
        result = run_backtest_all_stocks(
            "20240102",
            "20240131",
            lambda df: df,
            ctx=ctx,
        )
    finally:
        shared_cache.cleanup()

    assert isinstance(result, BatchBacktestResult)
    assert seen["price_cache"] is not None
    assert getattr(seen["price_cache"], "worker_shared_proxy_enabled", False) is True


def test_run_backtest_all_stocks_reuses_shared_stock_code_list_helper_for_universe_df():
    cfg = _make_cfg()
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
    )
    universe_df = pd.DataFrame({"stock_code": ["AAA.SZ", "BBB.SZ"]})
    seen_codes: list[str] = []

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        seen_codes.append(stock_code)
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    with patch("backtest.engine_batch.build_backtest_universe_df", return_value=universe_df), patch(
        "backtest.engine_batch._backtest_stock_code_list",
        return_value=["ZETA.SZ"],
    ) as stock_code_list_mock, patch(
        "backtest.engine_batch_worker.backtest_one_stock",
        side_effect=_fake_backtest_one_stock,
    ):
        results = run_backtest_all_stocks(
            "20240101",
            "20240131",
            trade_func=lambda df: df,
            execution_policy=ctx.execution_policy,
            compute_metrics_override=False,
            ctx=ctx,
        )

    stock_code_list_mock.assert_called_once_with(universe_df)
    assert [row["stock_code"] for row in results.summaries] == ["ZETA.SZ"]
    assert seen_codes == ["ZETA.SZ"]


def test_unique_warmup_shortfalls_keeps_latest_per_code_and_preserves_blank_entries() -> None:
    result = _unique_warmup_shortfalls(
        [
            {"_warmup_shortfall": {"stock_code": "AAA.SZ", "pre_count": 1}},
            {"_warmup_shortfall": {"stock_code": "", "pre_count": 2}},
            {"_warmup_shortfall": {"stock_code": "BBB.SZ", "pre_count": 3}},
        ],
        [
            {"_warmup_shortfall": {"stock_code": "AAA.SZ", "pre_count": 4}},
            {"_warmup_shortfall": {"stock_code": "", "pre_count": 5}},
            {"other": "ignored"},
        ],
    )

    assert result == [
        {"stock_code": "AAA.SZ", "pre_count": 4},
        {"stock_code": "", "pre_count": 2},
        {"stock_code": "BBB.SZ", "pre_count": 3},
        {"stock_code": "", "pre_count": 5},
    ]


def test_batch_result_accumulator_collects_fast_payload_and_builds_result() -> None:
    signal_df = pd.DataFrame({"stock_code": ["AAA.SZ"], "direction": ["buy"]})
    price_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "close": [10.0]})
    skip_item = {"stock_code": "BBB.SZ", "_skip_reason": "empty_price", "_skip_error": "missing"}
    accumulator = BatchResultAccumulator()

    accumulator.collect(
        {
            "stock_code": "AAA.SZ",
            "summary": {
                "stock_code": "AAA.SZ",
                "买入信号数": 1,
                "_t1_shift_cnt": 2,
                "_t1_shift_fail_cnt": 1,
            },
            "signal_df": signal_df,
            "price_df": price_df,
        },
        fast_pipeline=True,
    )
    accumulator.collect(skip_item, fast_pipeline=True)

    result = accumulator.to_batch_result(stage_timings={"batch_collect_results": 0.01})

    assert accumulator.t1_total_shift == 2
    assert accumulator.t1_total_fail == 1
    assert accumulator.t1_stock_cnt == 1
    assert result.summaries == [{"stock_code": "AAA.SZ", "买入信号数": 1}]
    assert result.summary_df is not None
    assert result.signal_frames == {"AAA.SZ": signal_df}
    assert result.price_frames == {"AAA.SZ": price_df}
    assert result.skipped == [skip_item]
    assert result.stage_timings_sec == {"batch_collect_results": 0.01}


def test_run_backtest_all_stocks_attaches_stock_basic_industry_when_requested():
    cfg = _make_cfg()
    cfg.portfolio = SimpleNamespace(
        enable_group_diversify=True,
        diversify_group_by="industry",
    )
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        stock_code_list=("AAA.SZ",),
    )
    seen: list[tuple[str, object]] = []

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        seen.append((stock_code, kwargs.get("stock_industry_map")))
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    stock_basic_df = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "stock_name": ["AAA", "BBB"],
            "industry": ["计算机", "电子"],
        }
    )

    with patch("backtest.engine_batch_support.get_all_stocks", return_value=stock_basic_df):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            results = run_backtest_all_stocks(
                "20240101",
                "20240131",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ"]
    assert seen == [("AAA.SZ", {"AAA.SZ": "计算机"})]


def test_run_backtest_all_stocks_serial_path_does_not_import_joblib():
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 1
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        stock_code_list=("AAA.SZ",),
    )
    original_import = builtins.__import__

    def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if str(name) == "joblib" or str(name).startswith("joblib."):
            raise AssertionError("serial path should not import joblib")
        if str(name) == "tqdm" or str(name).startswith("tqdm."):
            raise AssertionError("quiet serial path should not import tqdm")
        return original_import(name, globals, locals, fromlist, level)

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    with patch("builtins.__import__", side_effect=_guarded_import):
        with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
            results = run_backtest_all_stocks(
                "20240101",
                "20240131",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ"]


def test_run_backtest_all_stocks_switches_to_threading_when_price_cache_present():
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 2
    price_cache = {
        "AAA.SZ": pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "close": [1.0]}),
    }
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=price_cache,
        stock_code_list=("AAA.SZ",),
    )
    captured: dict[str, object] = {}

    class _FakeParallel:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def __call__(self, tasks):
            initializer = captured.get("initializer")
            initargs = captured.get("initargs", ())
            if callable(initializer):
                initializer(*initargs)
            list(tasks)
            return []

    with patch.dict("os.environ", {}, clear=False):
        with patch("joblib.Parallel", _FakeParallel):
            run_backtest_all_stocks(
                "20240101",
                "20240131",
                trade_func=lambda df: df,
                execution_policy=ctx.execution_policy,
                compute_metrics_override=False,
                ctx=ctx,
            )

    assert captured["backend"] == "threading"


def test_run_parallel_results_with_fallback_retries_threading_after_loky_permission_error():
    seen: list[str] = []

    def _run_parallel(backend_name: str):
        seen.append(backend_name)
        if backend_name == "loky":
            raise PermissionError(13, "拒绝访问。")
        return f"{backend_name}-result"

    with patch("backtest.engine_batch.log_warn") as warn_mock:
        out = _run_parallel_results_with_fallback(
            BatchBackendPolicy(
                requested_mode="auto",
                candidate_backend="loky",
                effective_backend="loky",
                reason="test",
                fallback_backends=("loky", "threading"),
            ),
            run_parallel_results=_run_parallel,
            run_serial_results=lambda: "serial-result",
        )

    assert out == "threading-result"
    assert seen == ["loky", "threading"]
    warn_mock.assert_called_once()
    assert "threading backend" in str(warn_mock.call_args[0][0])


def test_run_parallel_results_with_fallback_downgrades_to_serial_when_threading_guard_blocks():
    seen: list[str] = []

    def _run_parallel(backend_name: str):
        seen.append(backend_name)
        raise PermissionError(13, "拒绝访问。")

    with patch("backtest.engine_batch.log_warn") as warn_mock:
        out = _run_parallel_results_with_fallback(
            BatchBackendPolicy(
                requested_mode="auto",
                candidate_backend="loky",
                effective_backend="loky",
                reason="test",
                fallback_backends=("loky",),
                fallback_guard_message="guard-message",
            ),
            run_parallel_results=_run_parallel,
            run_serial_results=lambda: "serial-result",
        )

    assert out == "serial-result"
    assert seen == ["loky"]
    assert warn_mock.call_count == 2
    assert "guard-message" in str(warn_mock.call_args_list[-1][0][0])


def test_run_parallel_results_with_fallback_downgrades_non_loky_permission_error_to_serial():
    seen: list[str] = []

    def _run_parallel(backend_name: str):
        seen.append(backend_name)
        raise PermissionError(13, "拒绝访问。")

    with patch("backtest.engine_batch.log_warn") as warn_mock:
        out = _run_parallel_results_with_fallback(
            BatchBackendPolicy(
                requested_mode="threading",
                candidate_backend="threading",
                effective_backend="threading",
                reason="test",
                fallback_backends=("threading",),
            ),
            run_parallel_results=_run_parallel,
            run_serial_results=lambda: "serial-result",
        )

    assert out == "serial-result"
    assert seen == ["threading"]
    warn_mock.assert_called_once()
    assert "已回退串行模式" in str(warn_mock.call_args[0][0])


def test_run_parallel_results_with_fallback_retries_after_recoverable_os_error():
    seen: list[str] = []

    def _run_parallel(backend_name: str):
        seen.append(backend_name)
        if backend_name == "loky":
            raise OSError(12, "Cannot allocate memory")
        return f"{backend_name}-result"

    out = _run_parallel_results_with_fallback(
        BatchBackendPolicy(
            requested_mode="auto",
            candidate_backend="loky",
            effective_backend="loky",
            reason="test",
            fallback_backends=("loky", "threading"),
        ),
        run_parallel_results=_run_parallel,
        run_serial_results=lambda: "serial-result",
    )

    assert out == "threading-result"
    assert seen == ["loky", "threading"]


def test_run_parallel_results_with_fallback_reraises_unrecoverable_backend_error():
    def _run_parallel(backend_name: str):
        raise ImportError("missing backend")

    with pytest.raises(ImportError, match="missing backend"):
        _run_parallel_results_with_fallback(
            BatchBackendPolicy(
                requested_mode="auto",
                candidate_backend="loky",
                effective_backend="loky",
                reason="test",
                fallback_backends=("loky", "threading"),
            ),
            run_parallel_results=_run_parallel,
            run_serial_results=lambda: "serial-result",
        )


def test_build_batch_plan_keeps_serial_for_single_job() -> None:
    plan = _build_batch_plan(
        stock_code_list=["AAA.SZ"],
        n_jobs=1,
        batch_size="auto",
        backend_mode="threading",
        price_cache=None,
    )

    assert plan.backend == "serial"
    assert plan.backend_policy.reason == "single_job_serial"
    assert plan.thread_guard_msg is None


def test_build_batch_plan_switches_loky_to_threading_for_mapping_cache() -> None:
    plan = _build_batch_plan(
        stock_code_list=["AAA.SZ"],
        n_jobs=2,
        batch_size="auto",
        backend_mode=None,
        price_cache={"AAA.SZ": object()},
    )

    assert plan.backend == "threading"
    assert plan.backend_policy.reason == "price_cache_requires_thread_backend"
    assert plan.backend_policy.fallback_backends == ("threading",)
    assert plan.thread_guard_msg is None


def test_build_batch_plan_returns_guard_for_unsafe_threading_mysql_reads() -> None:
    plan = _build_batch_plan(
        stock_code_list=["AAA.SZ"],
        n_jobs=2,
        batch_size="auto",
        backend_mode="threading",
        price_cache=None,
    )

    assert plan.backend == "serial"
    assert plan.backend_policy.reason == "threading_guard_blocked"
    assert plan.thread_guard_msg is not None
    assert "pool_size=1" in plan.thread_guard_msg


def test_build_loky_parallel_kwargs_preserves_worker_init_contract() -> None:
    policy = _make_policy()
    cfg = _make_cfg()
    price_cache = {"AAA.SZ": object()}
    stock_industry_map = {"AAA.SZ": "计算机"}
    resolved_window = ("20231225", "20240131", pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-31"))
    kwargs = _build_loky_parallel_kwargs(
        start_time="20240101",
        end_time="20240131",
        compute_metrics=False,
        fast_pipeline=True,
        execution_policy=policy,
        resolved_window=resolved_window,
        worker_cfg=cfg,
        price_cache=price_cache,
        shared_worker_df_cache_limit=7,
        stock_industry_map=stock_industry_map,
        market_rank_store="rank-store",
    )

    assert kwargs["inner_max_num_threads"] == 1
    assert kwargs["initializer"] is _init_batch_worker
    assert kwargs["initargs"] == (
        "20240101",
        "20240131",
        None,
        False,
        True,
        True,
        policy,
        resolved_window,
        True,
        False,
        cfg,
        price_cache,
        7,
        stock_industry_map,
        "rank-store",
    )


def test_build_single_stock_run_kwargs_preserves_direct_runner_contract() -> None:
    policy = _make_policy()
    cfg = _make_cfg()
    spec = _make_spec()
    price_cache = {"AAA.SZ": object()}
    stock_industry_map = {"AAA.SZ": "计算机"}
    resolved_window = ("20231225", "20240131", pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-31"))

    kwargs = _build_single_stock_run_kwargs(
        compute_metrics=False,
        fast_pipeline=True,
        execution_policy=policy,
        resolved_window=resolved_window,
        strategy_module_name="strategy_library.generated.alpha",
        cfg=cfg,
        worker_spec=spec,
        price_cache=price_cache,
        stock_industry_map=stock_industry_map,
        market_rank_store="rank-store",
    )

    assert kwargs == {
        "compute_metrics": False,
        "return_payload": True,
        "return_status": True,
        "execution_policy": policy,
        "resolved_window": resolved_window,
        "strategy_module_name": "strategy_library.generated.alpha",
        "aggregate_t1_stats": True,
        "offset_clamp_log": False,
        "cfg": cfg,
        "spec": spec,
        "price_cache": price_cache,
        "stock_industry_map": stock_industry_map,
        "market_rank_store": "rank-store",
    }


def test_normalize_parallel_backend_name_defaults_invalid_values_to_loky():
    assert _normalize_parallel_backend_name(None) == "loky"
    assert _normalize_parallel_backend_name("") == "loky"
    assert _normalize_parallel_backend_name("  THREADING  ") == "threading"
    assert _normalize_parallel_backend_name("weird-backend") == "loky"


def test_run_backtest_all_stocks_blocks_unsafe_threading_mysql_reads():
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 2
    ctx = create_backtest_context(
        cfg=cfg,
        spec=_make_spec(),
        execution_policy=_make_policy(),
        risk_cfg=None,
        stock_code_list=("AAA.SZ",),
    )

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    class _ForbiddenParallel:
        def __init__(self, **kwargs):
            raise AssertionError("unsafe threading path should downgrade to serial before Parallel")

    with patch.dict("os.environ", {"JOBLIB_BACKEND": "threading"}, clear=False):
        with patch("joblib.Parallel", _ForbiddenParallel):
            with patch("backtest.engine_batch.log_warn") as warn_mock:
                with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
                    results = run_backtest_all_stocks(
                        "20240101",
                        "20240131",
                        trade_func=lambda df: df,
                                execution_policy=ctx.execution_policy,
                        compute_metrics_override=False,
                        ctx=ctx,
                    )

    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ"]
    warn_mock.assert_called_once()
    assert "pool_size=1" in str(warn_mock.call_args[0][0])
    assert "已显式回退串行模式" in str(warn_mock.call_args[0][0])


def test_run_backtest_all_stocks_invalid_backend_env_falls_back_to_loky():
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 2
    shared_cache = SharedPriceFrameCache.from_frames(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SZ"],
                    "open": [1.0],
                    "high": [1.0],
                    "low": [1.0],
                    "close": [1.0],
                }
            )
        }
    )
    try:
        ctx = create_backtest_context(
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=None,
            price_cache=shared_cache,
            stock_code_list=("AAA.SZ",),
        )
        captured: dict[str, object] = {}

        class _FakeParallel:
            def __init__(self, **kwargs):
                captured.update(kwargs)

            def __call__(self, tasks):
                return []

        with patch.dict("os.environ", {"JOBLIB_BACKEND": " weird-backend "}, clear=False):
            with patch("joblib.Parallel", _FakeParallel):
                run_backtest_all_stocks(
                    "20240101",
                    "20240131",
                    trade_func=lambda df: df,
                    execution_policy=ctx.execution_policy,
                    compute_metrics_override=False,
                    ctx=ctx,
                )
    finally:
        shared_cache.cleanup()

    assert captured["backend"] == "loky"


def test_run_backtest_all_stocks_falls_back_to_threading_when_loky_init_denied():
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 2
    shared_cache = SharedPriceFrameCache.from_frames(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SZ"],
                    "open": [1.0],
                    "high": [1.0],
                    "low": [1.0],
                    "close": [1.0],
                }
            )
        }
    )
    captured: list[dict[str, object]] = []
    try:
        ctx = create_backtest_context(
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=None,
            price_cache=shared_cache,
            stock_code_list=("AAA.SZ",),
        )

        class _FakeParallel:
            def __init__(self, **kwargs):
                captured.append(dict(kwargs))
                if kwargs.get("backend") == "loky":
                    raise PermissionError(13, "拒绝访问。")

            def __call__(self, tasks):
                list(tasks)
                return []

        with patch.dict("os.environ", {}, clear=False):
            with patch("joblib.Parallel", _FakeParallel):
                with patch("backtest.engine_batch.log_warn") as warn_mock:
                    run_backtest_all_stocks(
                        "20240101",
                        "20240131",
                        trade_func=lambda df: df,
                                execution_policy=ctx.execution_policy,
                        compute_metrics_override=False,
                        ctx=ctx,
                    )
    finally:
        shared_cache.cleanup()

    assert [row["backend"] for row in captured] == ["loky", "threading"]
    warn_mock.assert_called_once()
    assert "threading backend" in str(warn_mock.call_args[0][0])


def test_run_backtest_all_stocks_falls_back_to_serial_when_joblib_backends_denied():
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 2
    shared_cache = SharedPriceFrameCache.from_frames(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SZ"],
                    "open": [1.0],
                    "high": [1.0],
                    "low": [1.0],
                    "close": [1.0],
                }
            )
        }
    )
    captured: list[dict[str, object]] = []

    class _FakeParallel:
        def __init__(self, **kwargs):
            captured.append(dict(kwargs))
            raise PermissionError(13, "拒绝访问。")

        def __call__(self, tasks):
            raise AssertionError("should not run parallel tasks")

    def _fake_backtest_one_stock(stock_code, *args, **kwargs):
        return {"stock_code": stock_code, "_t_read_sec": 0.0}

    try:
        ctx = create_backtest_context(
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=None,
            price_cache=shared_cache,
            stock_code_list=("AAA.SZ",),
        )
        with patch.dict("os.environ", {}, clear=False):
            with patch("joblib.Parallel", _FakeParallel):
                with patch("backtest.engine_batch.log_warn") as warn_mock:
                    with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
                        results = run_backtest_all_stocks(
                            "20240101",
                            "20240131",
                            trade_func=lambda df: df,
                                        execution_policy=ctx.execution_policy,
                            compute_metrics_override=False,
                            ctx=ctx,
                        )
    finally:
        shared_cache.cleanup()

    assert [row["backend"] for row in captured] == ["loky", "threading"]
    assert [row["stock_code"] for row in results.summaries] == ["AAA.SZ"]
    assert warn_mock.call_count == 2
    assert "串行模式" in str(warn_mock.call_args_list[-1][0][0])


def test_read_price_df_uses_shared_price_cache_slice_without_mysql():
    shared_cache = SharedPriceFrameCache.from_frames(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
                    "stock_code": ["AAA.SZ"] * 4,
                    "stock_name": ["AAA"] * 4,
                    "open": [1.0, 2.0, 3.0, 4.0],
                    "high": [1.5, 2.5, 3.5, 4.5],
                    "low": [0.5, 1.5, 2.5, 3.5],
                    "close": [1.1, 2.1, 3.1, 4.1],
                    "volume": [10.0, 20.0, 30.0, 40.0],
                }
            )
        }
    )
    try:
        with patch("backtest.engine_one_stock_data.read_ohlcv_from_mysql", side_effect=AssertionError("should not hit mysql")):
            df, _elapsed = _read_price_df(
                stock_code="AAA.SZ",
                start_time_read="20240102",
                end_time_read="20240103",
                price_cache=shared_cache,
            )
    finally:
        shared_cache.cleanup()

    assert df["trade_date"].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert df["stock_name"].tolist() == ["AAA", "AAA"]
    assert df["volume"].tolist() == [20.0, 30.0]


def test_run_backtest_all_stocks_keeps_loky_when_shared_cache_present():
    cfg = _make_cfg()
    cfg.joblib.n_jobs = 2
    shared_cache = SharedPriceFrameCache.from_frames(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SZ"],
                    "open": [1.0],
                    "high": [1.0],
                    "low": [1.0],
                    "close": [1.0],
                }
            )
        }
    )
    try:
        ctx = create_backtest_context(
            cfg=cfg,
            spec=_make_spec(),
            execution_policy=_make_policy(),
            risk_cfg=None,
            price_cache=shared_cache,
            stock_code_list=("AAA.SZ",),
        )
        captured: dict[str, object] = {}

        class _FakeParallel:
            def __init__(self, **kwargs):
                captured.update(kwargs)

            def __call__(self, tasks):
                initializer = captured.get("initializer")
                initargs = captured.get("initargs", ())
                if callable(initializer):
                    initializer(*initargs)
                list(tasks)
                return []

        with patch.dict("os.environ", {}, clear=False):
            with patch("joblib.Parallel", _FakeParallel):
                run_backtest_all_stocks(
                    "20240101",
                    "20240131",
                    trade_func=lambda df: df,
                        execution_policy=ctx.execution_policy,
                    compute_metrics_override=False,
                    ctx=ctx,
                )
    finally:
        shared_cache.cleanup()

    assert captured["backend"] == "loky"
    assert callable(captured["initializer"])


def test_worker_shared_price_cache_proxy_reuses_slice_and_preserves_base_frame():
    class _FakeSharedCache:
        def __init__(self):
            self.calls = 0

        def slice_df(self, stock_code, start_date, end_date):
            self.calls += 1
            return pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                    "stock_code": [stock_code, stock_code],
                    "open": [1.0, 2.0],
                    "high": [1.0, 2.0],
                    "low": [1.0, 2.0],
                    "close": [1.0, 2.0],
                }
            )

    cache = _FakeSharedCache()
    proxy = _WorkerSharedPriceCacheProxy(cache, max_entries=4)
    old_copy_on_write = bool(getattr(pd.options.mode, "copy_on_write", False))
    if hasattr(pd.options.mode, "copy_on_write"):
        pd.options.mode.copy_on_write = True
    try:
        df1 = proxy.slice_df("AAA.SZ", "20240101", "20240131")
        df1.loc[0, "close"] = 99.0
        df2 = proxy.slice_df("AAA.SZ", "20240101", "20240131")
    finally:
        if hasattr(pd.options.mode, "copy_on_write"):
            pd.options.mode.copy_on_write = old_copy_on_write

    assert cache.calls == 1
    assert df2["close"].tolist() == [1.0, 2.0]


def test_worker_df_cache_limit_scales_with_universe_size():
    with patch.dict("os.environ", {"BATCH_PRICE_DF_CACHE_SIZE": ""}, clear=False):
        limit = _worker_df_cache_limit(stock_count=1946, n_jobs=8)

    assert limit >= 244
    assert limit <= 1946


def test_build_parallel_worker_cfg_normalizes_strategy_specific_paths():
    base_cfg = get_config(reload=True)
    cfg_a = _build_strategy_cfg(base_cfg, module="strategy_library.generated.alpha", out_root=ROOT / "_pytest_tmp" / "alpha")
    cfg_b = _build_strategy_cfg(base_cfg, module="strategy_library.generated.beta", out_root=ROOT / "_pytest_tmp" / "beta")

    worker_cfg_a = _build_parallel_worker_cfg(cfg_a, fast_pipeline=True, write_outputs=False)
    worker_cfg_b = _build_parallel_worker_cfg(cfg_b, fast_pipeline=True, write_outputs=False)

    assert worker_cfg_a == worker_cfg_b
    assert worker_cfg_a.strategy.module == ""
    assert worker_cfg_a.paths.signal_data == worker_cfg_b.paths.signal_data


def test_resolve_worker_price_cache_state_reuses_existing_proxy_for_same_signature():
    class _FakeSharedCache:
        def signature(self):
            return (("AAA.SZ", "sig-a"),)

        def slice_df(self, stock_code, start_date, end_date):
            return None

    cache = _FakeSharedCache()
    existing_proxy = engine_batch_worker_module._WorkerSharedPriceCacheProxy(cache, max_entries=4)

    worker_price_cache, next_proxy, next_key = engine_batch_worker_module._resolve_worker_price_cache_state(
        cache,
        worker_df_cache_limit=7,
        shared_proxy=existing_proxy,
        shared_proxy_key=(("AAA.SZ", "sig-a"),),
    )

    assert worker_price_cache is existing_proxy
    assert next_proxy is existing_proxy
    assert next_key == (("AAA.SZ", "sig-a"),)


def test_resolve_worker_price_cache_state_clears_proxy_for_non_shared_cache():
    worker_price_cache, next_proxy, next_key = engine_batch_worker_module._resolve_worker_price_cache_state(
        {"AAA.SZ": object()},
        worker_df_cache_limit=7,
        shared_proxy=object(),
        shared_proxy_key=(("AAA.SZ", "sig-a"),),
    )

    assert isinstance(worker_price_cache, dict)
    assert next_proxy is None
    assert next_key is None


def test_resolve_worker_price_cache_state_keeps_mapping_adapter_without_shared_proxy():
    adapter = adapt_batch_price_cache(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "close": [1.0],
                }
            )
        }
    )

    worker_price_cache, next_proxy, next_key = engine_batch_worker_module._resolve_worker_price_cache_state(
        adapter,
        worker_df_cache_limit=7,
        shared_proxy=object(),
        shared_proxy_key=(("AAA.SZ", "sig-a"),),
    )

    assert worker_price_cache is adapter
    assert next_proxy is None
    assert next_key is None
    assert worker_price_cache.slice_df("AAA.SZ", "20240102", "20240102")["close"].tolist() == [1.0]


def test_build_batch_worker_params_copies_industry_map_and_resets_runtime_fields():
    stock_industry_map = {"AAA.SZ": "计算机"}
    params = engine_batch_worker_module._build_batch_worker_params(
        start_time="20240101",
        end_time="20240131",
        trade_func=None,
        compute_metrics=False,
        return_payload=False,
        return_status=True,
        execution_policy=_make_policy(),
        resolved_window=None,
        aggregate_t1_stats=True,
        offset_clamp_log=False,
        cfg=_make_cfg(),
        price_cache=None,
        stock_industry_map=stock_industry_map,
    )
    stock_industry_map["BBB.SZ"] = "银行"

    assert params["base_trade_func"] is None
    assert params["strategy"] is None
    assert params["strategy_module_name"] is None
    assert params["spec"] is None
    assert params["stock_industry_map"] == {"AAA.SZ": "计算机"}


def test_build_batch_worker_runtime_key_normalizes_blank_module_and_uses_offset_days():
    cfg = _make_cfg()
    cfg.backtest.offset_days = 5
    params = engine_batch_worker_module._build_batch_worker_params(
        start_time="20240101",
        end_time="20240131",
        trade_func=None,
        compute_metrics=False,
        return_payload=False,
        return_status=True,
        execution_policy=_make_policy(),
        resolved_window=None,
        aggregate_t1_stats=True,
        offset_clamp_log=False,
        cfg=cfg,
        price_cache=None,
        stock_industry_map=None,
    )

    runtime_key = engine_batch_worker_module._build_batch_worker_runtime_key(params, "  ")

    assert runtime_key == (None, "20240101", "20240131", 5)


def test_require_batch_worker_params_returns_mapping_or_raises():
    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    try:
        _set_worker_runtime(params={"start_time": "20240101"})
        assert engine_batch_worker_module._require_batch_worker_params() == {
            "start_time": "20240101"
        }

        _set_worker_runtime(params={})
        try:
            engine_batch_worker_module._require_batch_worker_params()
        except RuntimeError as exc:
            assert "batch worker params not initialized" in str(exc)
        else:
            raise AssertionError("expected RuntimeError when worker params are missing")
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)


def test_build_batch_worker_run_kwargs_preserves_worker_forwarding_contract():
    params = engine_batch_worker_module._build_batch_worker_params(
        start_time="20240101",
        end_time="20240131",
        trade_func=lambda df: df,
        compute_metrics=False,
        return_payload=True,
        return_status=True,
        execution_policy=_make_policy(),
        resolved_window=("warm", "trade"),
        aggregate_t1_stats=False,
        offset_clamp_log=True,
        cfg=_make_cfg(),
        price_cache={"AAA.SZ": object()},
        stock_industry_map={"AAA.SZ": "计算机"},
        market_rank_store="rank-store",
    )
    params["strategy"] = "strategy-object"
    params["strategy_module_name"] = "strategy_library.generated.alpha"
    params["spec"] = _make_spec()

    kwargs = engine_batch_worker_module._build_batch_worker_run_kwargs(params)

    assert kwargs == {
        "strategy": "strategy-object",
        "compute_metrics": False,
        "return_payload": True,
        "return_status": True,
        "execution_policy": params["execution_policy"],
        "resolved_window": ("warm", "trade"),
        "strategy_module_name": "strategy_library.generated.alpha",
        "aggregate_t1_stats": False,
        "offset_clamp_log": True,
        "cfg": params["cfg"],
        "spec": params["spec"],
        "price_cache": {"AAA.SZ": params["price_cache"]["AAA.SZ"]},
        "stock_industry_map": {"AAA.SZ": "计算机"},
        "market_rank_store": "rank-store",
    }


def test_resolve_batch_worker_strategy_state_reuses_existing_trade_func_without_module():
    base_trade_func = lambda df: df
    strategy, trade_func = engine_batch_worker_module._resolve_batch_worker_strategy_state(
        {"base_trade_func": base_trade_func, "trade_func": lambda df: "stale"},
        strategy_module_name=None,
    )

    assert strategy is None
    assert trade_func is base_trade_func


def test_apply_batch_worker_runtime_state_resets_previous_strategy_and_updates_runtime_key():
    previous_strategy = SimpleNamespace(trade_function=lambda df: df)
    next_strategy = SimpleNamespace(trade_function=lambda df: df)
    runtime_key = ("strategy_library.generated.alpha", "20240101", "20240131", 0)
    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    observed_strategy_key = None
    try:
        _set_worker_runtime(strategy_key=("old", "20240101", "20240131", 0))
        params = {
            "strategy": previous_strategy,
            "trade_func": previous_strategy.trade_function,
        }
        with patch("backtest.engine_batch_worker.reset_all") as reset_mock:
            with patch("backtest.engine_batch_worker.load_strategy_cached", return_value=next_strategy) as load_mock:
                engine_batch_worker_module._apply_batch_worker_runtime_state(
                    params,
                    runtime_key=runtime_key,
                    strategy_module_name="strategy_library.generated.alpha",
                )
                observed_strategy_key = _worker_runtime().strategy_key
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)

    load_mock.assert_called_once_with("strategy_library.generated.alpha")
    reset_mock.assert_called_once_with(
        strategy=previous_strategy,
        clear_strategy_cache=True,
    )
    assert params["strategy"] is next_strategy
    assert params["trade_func"] is next_strategy.trade_function
    assert params["strategy_module_name"] == "strategy_library.generated.alpha"
    assert observed_strategy_key == runtime_key


def test_apply_batch_worker_runtime_state_restores_base_trade_func_when_module_clears():
    base_trade_func = lambda df: ("base", df)
    previous_strategy = SimpleNamespace(trade_function=lambda df: ("strategy", df))
    runtime_key = (None, "20240101", "20240131", 0)
    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    try:
        _set_worker_runtime(strategy_key=("strategy_library.generated.alpha", "20240101", "20240131", 0))
        params = {
            "base_trade_func": base_trade_func,
            "strategy": previous_strategy,
            "trade_func": previous_strategy.trade_function,
        }
        with patch("backtest.engine_batch_worker.reset_all") as reset_mock:
            strategy, trade_func = engine_batch_worker_module._resolve_batch_worker_strategy_state(
                params,
                strategy_module_name=None,
            )
            engine_batch_worker_module._apply_batch_worker_runtime_state(
                params,
                runtime_key=runtime_key,
                strategy_module_name=None,
            )
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)

    assert strategy is None
    assert trade_func is base_trade_func
    reset_mock.assert_called_once_with(
        strategy=previous_strategy,
        clear_strategy_cache=True,
    )
    assert params["strategy"] is None
    assert params["trade_func"] is base_trade_func
    assert params["strategy_module_name"] is None


def test_init_batch_worker_sets_only_static_worker_state():
    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    try:
        _set_worker_runtime(strategy_key=("x", "y", "z", 1))
        _init_batch_worker(
            "20240101",
            "20240131",
            None,
            False,
            False,
            True,
            _make_policy(),
            None,
            True,
            False,
            _make_cfg(),
            None,
            None,
        )
        runtime = _worker_runtime()
        params = dict(runtime.params)
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)

    assert params["strategy"] is None
    assert params["trade_func"] is None
    assert params["spec"] is None
    assert runtime.strategy_key is None


def test_init_batch_worker_reuses_shared_proxy_for_same_cache_signature():
    class _FakeSharedCache:
        def __init__(self, signature_value):
            self._signature_value = signature_value

        def signature(self):
            return self._signature_value

        def slice_df(self, stock_code, start_date, end_date):
            return None

    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    try:
        _set_worker_runtime()

        first_cache = _FakeSharedCache((("AAA.SZ", "sig-a"),))
        second_cache = _FakeSharedCache((("AAA.SZ", "sig-a"),))

        _init_batch_worker(
            "20240101",
            "20240131",
            None,
            False,
            False,
            True,
            _make_policy(),
            None,
            True,
            False,
            _make_cfg(),
            first_cache,
            7,
        )
        first_runtime = _worker_runtime()
        first_proxy = first_runtime.shared_proxy
        first_params_cache = first_runtime.params["price_cache"]

        _init_batch_worker(
            "20240101",
            "20240131",
            None,
            False,
            False,
            True,
            _make_policy(),
            None,
            True,
            False,
            _make_cfg(),
            second_cache,
            7,
        )
        second_runtime = _worker_runtime()
        second_proxy = second_runtime.shared_proxy
        second_params_cache = second_runtime.params["price_cache"]
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)

    assert isinstance(first_proxy, engine_batch_worker_module._WorkerSharedPriceCacheProxy)
    assert second_proxy is first_proxy
    assert first_params_cache is first_proxy
    assert second_params_cache is second_proxy


def test_init_batch_worker_rebuilds_shared_proxy_when_cache_signature_changes():
    class _FakeSharedCache:
        def __init__(self, signature_value):
            self._signature_value = signature_value

        def signature(self):
            return self._signature_value

        def slice_df(self, stock_code, start_date, end_date):
            return None

    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    try:
        _set_worker_runtime()

        _init_batch_worker(
            "20240101",
            "20240131",
            None,
            False,
            False,
            True,
            _make_policy(),
            None,
            True,
            False,
            _make_cfg(),
            _FakeSharedCache((("AAA.SZ", "sig-a"),)),
            7,
        )
        first_proxy = _worker_runtime().shared_proxy

        _init_batch_worker(
            "20240101",
            "20240131",
            None,
            False,
            False,
            True,
            _make_policy(),
            None,
            True,
            False,
            _make_cfg(),
            _FakeSharedCache((("AAA.SZ", "sig-b"),)),
            7,
        )
        second_runtime = _worker_runtime()
        second_proxy = second_runtime.shared_proxy
        second_key = second_runtime.shared_proxy_key
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)

    assert isinstance(first_proxy, engine_batch_worker_module._WorkerSharedPriceCacheProxy)
    assert isinstance(second_proxy, engine_batch_worker_module._WorkerSharedPriceCacheProxy)
    assert second_proxy is not first_proxy
    assert second_key == (("AAA.SZ", "sig-b"),)


def test_ensure_batch_worker_runtime_preloads_strategy_once_for_worker():
    fake_strategy = SimpleNamespace(trade_function=lambda df: df)
    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    observed_strategy = None
    observed_trade_func = None
    try:
        _set_worker_runtime()
        _init_batch_worker(
            "20240101",
            "20240131",
            None,
            False,
            False,
            True,
            _make_policy(),
            None,
            True,
            False,
            _make_cfg(),
            None,
            None,
        )
        with patch("backtest.engine_batch_worker.load_strategy_cached", return_value=fake_strategy) as load_mock:
            _ensure_batch_worker_runtime("strategy_library.generated.alpha", _make_spec())
            observed_strategy = _worker_runtime().params["strategy"]
            observed_trade_func = _worker_runtime().params["trade_func"]
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)

    assert load_mock.call_count == 1
    assert observed_strategy is fake_strategy
    assert observed_trade_func is fake_strategy.trade_function


def test_ensure_batch_worker_runtime_resets_state_only_when_strategy_changes():
    alpha_strategy = SimpleNamespace(trade_function=lambda df: df)
    beta_strategy = SimpleNamespace(trade_function=lambda df: df)
    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    try:
        _set_worker_runtime()
        _init_batch_worker(
            "20240101",
            "20240131",
            None,
            False,
            False,
            True,
            _make_policy(),
            None,
            True,
            False,
            _make_cfg(),
            None,
            None,
        )
        with patch("backtest.engine_batch_worker.reset_all") as reset_mock:
            with patch("backtest.engine_batch_worker.load_strategy_cached", side_effect=[alpha_strategy, alpha_strategy, beta_strategy]):
                _ensure_batch_worker_runtime("strategy_library.generated.alpha", _make_spec())
                _ensure_batch_worker_runtime("strategy_library.generated.alpha", _make_spec())
                _ensure_batch_worker_runtime("strategy_library.generated.beta", _make_spec())
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)

    assert reset_mock.call_count == 1
    reset_mock.assert_called_once_with(
        strategy=alpha_strategy,
        clear_strategy_cache=True,
    )


def test_ensure_batch_worker_runtime_resets_state_when_window_changes_even_if_module_same():
    alpha_strategy = SimpleNamespace(trade_function=lambda df: df)
    beta_strategy = SimpleNamespace(trade_function=lambda df: df)
    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    try:
        cfg = _make_cfg()
        _set_worker_runtime()
        _init_batch_worker(
            "20240101",
            "20240131",
            None,
            False,
            False,
            True,
            _make_policy(),
            None,
            True,
            False,
            cfg,
            None,
            None,
        )
        with patch("backtest.engine_batch_worker.reset_all") as reset_mock:
            with patch("backtest.engine_batch_worker.load_strategy_cached", side_effect=[alpha_strategy, beta_strategy]):
                _ensure_batch_worker_runtime("strategy_library.generated.alpha", _make_spec())
                cfg.backtest.offset_days = 5
                _ensure_batch_worker_runtime("strategy_library.generated.alpha", _make_spec())
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)

    reset_mock.assert_called_once_with(
        strategy=alpha_strategy,
        clear_strategy_cache=True,
    )


def test_run_backtest_all_stocks_uses_stable_loky_initargs_across_strategies():
    base_cfg = get_config(reload=True)
    base_cfg = replace(
        base_cfg,
        run=replace(base_cfg.run, fast_pipeline=True, quiet=True, compute_metrics=False),
        joblib=replace(base_cfg.joblib, n_jobs=2, batch_size="auto"),
    )
    cfg_a = _build_strategy_cfg(base_cfg, module="strategy_library.generated.alpha", out_root=ROOT / "_pytest_tmp" / "alpha")
    cfg_b = _build_strategy_cfg(base_cfg, module="strategy_library.generated.beta", out_root=ROOT / "_pytest_tmp" / "beta")
    captured: list[dict[str, object]] = []

    class _FakeParallel:
        def __init__(self, **kwargs):
            captured.append(dict(kwargs))

        def __call__(self, tasks):
            return []

    with patch.dict("os.environ", {}, clear=False):
        with patch("joblib.Parallel", _FakeParallel):
            run_backtest_all_stocks(
                "20240101",
                "20240131",
                trade_func=lambda df: df,
                execution_policy=_make_policy(),
                compute_metrics_override=False,
                ctx=create_backtest_context(
                    cfg=cfg_a,
                    spec=_make_spec(),
                    execution_policy=_make_policy(),
                    risk_cfg=None,
                        stock_code_list=("AAA.SZ",),
                ),
            )
            run_backtest_all_stocks(
                "20240101",
                "20240131",
                trade_func=lambda df: df,
                execution_policy=_make_policy(),
                compute_metrics_override=False,
                ctx=create_backtest_context(
                    cfg=cfg_b,
                    spec=_make_spec(),
                    execution_policy=_make_policy(),
                    risk_cfg=None,
                        stock_code_list=("AAA.SZ",),
                ),
            )

    assert len(captured) == 2
    assert captured[0]["backend"] == "loky"
    assert captured[0]["initargs"] == captured[1]["initargs"]


def test_get_strategy_runtime_specs_matches_individual_helpers():
    strategy = SimpleNamespace(
        STRATEGY_META={
            "sort_spec": ("-score",),
            "portfolio_num_j": 2,
            "portfolio_num_i": 3,
            "use_index_timing": False,
            "use_board_timing": False,
            "risk_control": {
                "enable_nv": True,
                "nv_warn": 0.91,
            },
        }
    )

    spec, risk_cfg = get_strategy_runtime_specs(module=strategy)

    assert spec == get_strategy_spec(module=strategy)
    assert risk_cfg == get_strategy_risk_config(module=strategy)


def test_build_strategy_cfg_updates_only_module_and_output_paths(tmp_path):
    base_cfg = get_config(reload=True)
    out_root = tmp_path / "alpha"

    cfg = _build_strategy_cfg(base_cfg, module="strategy_library.generated.alpha", out_root=out_root)

    assert cfg.strategy.module == "strategy_library.generated.alpha"
    assert cfg.paths.data_root == out_root
    assert cfg.paths.signal_data == out_root / "signal_data"
    assert cfg.paths.stock_data == out_root / "stock_data"
    assert cfg.paths.repo_root == base_cfg.paths.repo_root
    assert base_cfg.strategy.module != cfg.strategy.module


def test_select_targets_in_dir_returns_module_names_for_repo_files():
    strategy_dir = ROOT / "strategy_library" / "validated"
    discovered = [strategy_dir / "ai_iterative_momentum.py"]

    targets = _select_targets_in_dir(["ai_iterative_momentum"], strategy_dir, discovered)

    assert targets == ["strategy_library.validated.ai_iterative_momentum"]
    assert _normalize_strategy_target(discovered[0]) == "strategy_library.validated.ai_iterative_momentum"


def test_select_targets_matches_discovered_stem_without_builtin_prefix():
    discovered = [
        "strategy_library.generated.bulk_10000_compact.compact_00001_adx_strength_breakout",
        "strategy_library.generated.bulk_10000_compact.compact_00002_adx_strength_breakout",
    ]

    targets = _select_targets(["compact_00001_adx_strength_breakout"], discovered)

    assert targets == [
        "strategy_library.generated.bulk_10000_compact.compact_00001_adx_strength_breakout"
    ]


def test_parse_cli_options_supports_equals_form(monkeypatch):
    monkeypatch.delenv("MULTI_STRATEGY_OUTPUT_DIR", raising=False)
    monkeypatch.delenv("MULTI_STRATEGY_KEEP_ARTIFACTS", raising=False)
    monkeypatch.delenv("STRATEGY_DIR", raising=False)

    opts = _parse_cli_options(
        [
            "--dir=strategy_library/custom",
            "--output-dir=output/tools/multi_strategy/custom",
            "--keep-artifacts",
            "grid_candidate",
        ]
    )

    assert opts.strategy_dir == Path("strategy_library/custom")
    assert opts.output_dir == Path("output/tools/multi_strategy/custom")
    assert opts.keep_artifacts is True
    assert opts.targets == ("grid_candidate",)


def test_run_one_uses_base_cfg_without_reloading_or_revalidating(tmp_path):
    base_cfg = get_config(reload=True)
    base_policy = get_execution_policy(base_cfg)
    fake_strategy = SimpleNamespace(trade_function=lambda df: df)
    fake_result = SimpleNamespace(
        final_net_value=1.12,
        max_drawdown=0.08,
        actual_segment_trade_count=5,
        actual_segment_win_rate=0.6,
    )
    out_root = tmp_path / "alpha"
    out_root.mkdir(parents=True, exist_ok=True)

    with patch("tools.multi_strategy_backtest.prepare_env", return_value=out_root):
        with patch("tools.multi_strategy_backtest.get_config", side_effect=AssertionError("should not reload config")):
            with patch("tools.multi_strategy_backtest.validate_config", side_effect=AssertionError("should not revalidate config")):
                with patch("tools.multi_strategy_backtest.load_strategy", return_value=fake_strategy) as load_mock:
                    with patch(
                        "tools.multi_strategy_backtest.get_strategy_runtime_specs",
                        return_value=({"top_n": 1}, {"enable_nv": False}),
                    ) as specs_mock:
                        with patch(
                            "tools.multi_strategy_backtest.run_portfolio_backtest_result",
                            return_value=fake_result,
                        ):
                            result = run_one(
                                "strategy_library.generated.alpha",
                                base_cfg=base_cfg,
                                base_execution_policy=base_policy,
                                stock_code_list=("AAA.SZ",),
                            )

    assert result.status == "completed"
    assert load_mock.call_count == 1
    assert specs_mock.call_count == 1
    assert result.run_meta_path is None
    assert result.engine == base_cfg.portfolio.engine
    assert result.transaction_cost_enabled == base_cfg.transaction_cost.enable


def test_run_one_resets_runtime_state_before_loading_strategy(tmp_path):
    base_cfg = get_config(reload=True)
    base_policy = get_execution_policy(base_cfg)
    fake_strategy = SimpleNamespace(trade_function=lambda df: df)
    fake_result = SimpleNamespace(
        final_net_value=1.08,
        max_drawdown=0.04,
        actual_segment_trade_count=3,
        actual_segment_win_rate=2 / 3,
    )
    out_root = tmp_path / "alpha"
    out_root.mkdir(parents=True, exist_ok=True)
    events: list[str] = []

    with patch("tools.multi_strategy_backtest.prepare_env", return_value=out_root):
        with patch(
            "tools.multi_strategy_backtest.reset_runtime_state",
            side_effect=lambda **kwargs: events.append(f"reset:{kwargs.get('clear_strategy_cache')}"),
        ):
            with patch(
                "tools.multi_strategy_backtest.load_strategy",
                side_effect=lambda module: events.append(f"load:{module}") or fake_strategy,
            ):
                with patch(
                    "tools.multi_strategy_backtest.get_strategy_runtime_specs",
                    return_value=({"top_n": 1}, {"enable_nv": False}),
                ):
                    with patch(
                        "tools.multi_strategy_backtest.run_portfolio_backtest_result",
                        return_value=fake_result,
                    ):
                        result = run_one(
                            "strategy_library.generated.alpha",
                            base_cfg=base_cfg,
                            base_execution_policy=base_policy,
                        )

    assert result.status == "completed"
    assert events[:2] == ["reset:True", "load:strategy_library.generated.alpha"]


def test_run_one_converts_strategy_spec_errors_to_result(tmp_path):
    base_cfg = get_config(reload=True)
    base_policy = get_execution_policy(base_cfg)
    fake_strategy = SimpleNamespace(trade_function=lambda df: df)
    out_root = tmp_path / "alpha"
    out_root.mkdir(parents=True, exist_ok=True)

    with patch("tools.multi_strategy_backtest.prepare_env", return_value=out_root):
        with patch("tools.multi_strategy_backtest.load_strategy", return_value=fake_strategy):
            with patch(
                "tools.multi_strategy_backtest.get_strategy_runtime_specs",
                side_effect=ValueError("bad STRATEGY_META"),
            ):
                with patch("tools.multi_strategy_backtest.run_portfolio_backtest_result") as run_mock:
                    result = run_one(
                        "strategy_library.generated.alpha",
                        base_cfg=base_cfg,
                        base_execution_policy=base_policy,
                    )

    assert result.status == "config_failed"
    assert result.error == "bad STRATEGY_META"
    run_mock.assert_not_called()


def test_run_one_syncs_config_cache_with_per_run_cfg(tmp_path):
    base_cfg = get_config(reload=True)
    base_policy = get_execution_policy(base_cfg)
    fake_strategy = SimpleNamespace(trade_function=lambda df: df)
    fake_result = SimpleNamespace(
        final_net_value=1.03,
        max_drawdown=0.01,
        actual_segment_trade_count=1,
        actual_segment_win_rate=1.0,
    )
    out_root = tmp_path / "alpha"
    out_root.mkdir(parents=True, exist_ok=True)
    cache_state = app_config_module.get_global_config_cache()
    original_cache = cache_state.peek()
    seen: dict[str, object] = {}

    def _fake_run(*args, **kwargs):
        cfg = kwargs["cfg"]
        cached_cfg = get_config()
        seen["cfg_module"] = cfg.strategy.module
        seen["cfg_data_root"] = cfg.paths.data_root
        seen["cached_module"] = cached_cfg.strategy.module
        seen["cached_data_root"] = cached_cfg.paths.data_root
        return fake_result

    with patch("tools.multi_strategy_backtest.prepare_env", return_value=out_root):
        with patch("tools.multi_strategy_backtest.load_strategy", return_value=fake_strategy):
            with patch(
                "tools.multi_strategy_backtest.get_strategy_runtime_specs",
                return_value=({"top_n": 1}, {"enable_nv": False}),
            ):
                with patch(
                    "tools.multi_strategy_backtest.run_portfolio_backtest_result",
                    side_effect=_fake_run,
                ):
                    result = run_one(
                        "strategy_library.generated.alpha",
                        base_cfg=base_cfg,
                        base_execution_policy=base_policy,
                    )

    assert result.status == "completed"
    assert seen["cfg_module"] == "strategy_library.generated.alpha"
    assert seen["cached_module"] == "strategy_library.generated.alpha"
    assert seen["cfg_data_root"] == out_root
    assert seen["cached_data_root"] == out_root
    assert cache_state.peek() is original_cache


def test_run_one_keeps_run_meta_when_cleanup_output_disabled(tmp_path):
    base_cfg = get_config(reload=True)
    base_policy = get_execution_policy(base_cfg)
    fake_strategy = SimpleNamespace(trade_function=lambda df: df)
    fake_result = SimpleNamespace(
        final_net_value=1.05,
        max_drawdown=0.03,
        signal_stock_count=7,
        actual_segment_trade_count=2,
        actual_segment_avg_trade_return=0.01,
        actual_segment_win_rate=0.5,
    )
    work_output = tmp_path / "_work"
    out_root = work_output / "alpha"

    with patch("tools.multi_strategy_backtest.prepare_env", return_value=out_root):
        with patch("tools.multi_strategy_backtest.load_strategy", return_value=fake_strategy):
            with patch(
                "tools.multi_strategy_backtest.get_strategy_runtime_specs",
                return_value=({"top_n": 1}, {"enable_nv": False}),
            ):
                with patch(
                    "tools.multi_strategy_backtest.run_portfolio_backtest_result",
                    return_value=fake_result,
                ):
                    result = run_one(
                        "strategy_library.generated.alpha",
                        base_cfg=base_cfg,
                        base_execution_policy=base_policy,
                        base_output=work_output,
                        cleanup_output=False,
                    )

    assert result.status == "completed"
    assert result.run_meta_path is not None
    assert result.run_meta_path.exists()
    assert result.run_meta_path.parent == work_output / "run_meta"


def test_summary_csv_writer_writes_header_only(tmp_path):
    output_dir = tmp_path / "multi_strategy"

    with SummaryCsvWriter(output_dir) as writer:
        summary_path = writer.path
    df = pd.read_csv(summary_path)

    assert summary_path.name == "summary.csv"
    assert df.columns.tolist() == [
        "module",
        "status",
        "duration_sec",
        "engine",
        "transaction_cost_enabled",
        "cum_return",
        "max_drawdown",
        "final_net_value",
        "trade_count",
        "win_rate",
        "git_commit",
        "git_dirty",
        "run_id",
        "run_meta_path",
        "output_dir",
        "error",
    ]
    assert df.empty


def test_summary_csv_writer_updates_file_incrementally(tmp_path):
    output_dir = tmp_path / "multi_strategy"
    with SummaryCsvWriter(output_dir) as writer:
        summary_path = writer.path
        writer.write(
            StrategyResult(
                module="strategy_library.generated.alpha",
                status="completed",
                duration=1.25,
                output_dir=output_dir / "_work" / "alpha",
                cum_return=0.1,
                max_drawdown=0.02,
                win_rate=0.5,
            )
        )
        df1 = pd.read_csv(summary_path)

        writer.write(
            StrategyResult(
                module="strategy_library.generated.beta",
                status="failed",
                duration=2.5,
                output_dir=output_dir / "_work" / "beta",
                error="boom",
            )
        )
        df2 = pd.read_csv(summary_path)

    assert df1["module"].tolist() == ["strategy_library.generated.alpha"]
    assert df2["module"].tolist() == ["strategy_library.generated.alpha", "strategy_library.generated.beta"]
    assert df2.loc[1, "status"] == "failed"
    assert df2.loc[1, "error"] == "boom"


def test_summary_csv_writer_write_many_includes_win_rate(tmp_path):
    output_dir = tmp_path / "multi_strategy"
    with SummaryCsvWriter(output_dir) as writer:
        summary_path = writer.path
        writer.write_many(
            [
                StrategyResult(
                    module="strategy_library.generated.alpha",
                    status="completed",
                    duration=1.234567,
                    output_dir=output_dir / "_work" / "alpha",
                    engine="slot",
                    transaction_cost_enabled=True,
                    cum_return=0.12,
                    max_drawdown=0.05,
                    final_net_value=1.12,
                    trade_count=3,
                    win_rate=0.6,
                    git_commit="abc123",
                    git_dirty=False,
                    run_id="run_alpha",
                    run_meta_path=output_dir / "run_meta" / "run_alpha.json",
                )
            ]
        )

    df = pd.read_csv(summary_path)

    assert df.columns.tolist() == [
        "module",
        "status",
        "duration_sec",
        "engine",
        "transaction_cost_enabled",
        "cum_return",
        "max_drawdown",
        "final_net_value",
        "trade_count",
        "win_rate",
        "git_commit",
        "git_dirty",
        "run_id",
        "run_meta_path",
        "output_dir",
        "error",
    ]
    assert df.loc[0, "engine"] == "slot"
    assert df.loc[0, "transaction_cost_enabled"] == 1
    assert df.loc[0, "win_rate"] == 0.6


def test_suppress_strategy_module_warnings_ignores_strategy_warning_only():
    strategy_namespace = {"warnings": warnings, "__name__": "strategy_library.generated.alpha"}
    helper_namespace = {"warnings": warnings, "__name__": "external.helper"}
    exec("def emit_warning():\n    warnings.warn('strategy warning', FutureWarning, stacklevel=1)\n", strategy_namespace)
    exec("def emit_warning():\n    warnings.warn('helper warning', FutureWarning, stacklevel=1)\n", helper_namespace)

    strategy_emit = strategy_namespace["emit_warning"]
    helper_emit = helper_namespace["emit_warning"]

    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        with _suppress_strategy_module_warnings("strategy_library.generated.alpha"):
            strategy_emit()
            helper_emit()

    messages = [str(item.message) for item in captured]
    assert "strategy warning" not in messages
    assert "helper warning" in messages


def test_run_batch_single_stock_worker_suppresses_strategy_warning_only():
    strategy_namespace = {"warnings": warnings, "__name__": "strategy_library.generated.alpha"}
    helper_namespace = {"warnings": warnings, "__name__": "external.helper"}
    exec("def emit_warning(_df=None):\n    warnings.warn('strategy warning', FutureWarning, stacklevel=1)\n", strategy_namespace)
    exec("def emit_warning():\n    warnings.warn('helper warning', FutureWarning, stacklevel=1)\n", helper_namespace)

    strategy_emit = strategy_namespace["emit_warning"]
    helper_emit = helper_namespace["emit_warning"]

    old_runtime = engine_batch_worker_module._WORKER_RUNTIME
    try:
        _set_worker_runtime(
            params={
                "start_time": "20240101",
                "end_time": "20240131",
                "base_trade_func": strategy_emit,
                "trade_func": strategy_emit,
                "compute_metrics": False,
                "return_payload": False,
                "return_status": False,
                "execution_policy": None,
                "resolved_window": None,
                "strategy_module_name": "strategy_library.generated.alpha",
                "aggregate_t1_stats": True,
                "offset_clamp_log": False,
                "cfg": None,
                "spec": None,
                "price_cache": None,
                "stock_industry_map": {},
                "strategy": None,
            }
        )

        def _fake_backtest_one_stock(_code, _start, _end, trade_func, **_kwargs):
            trade_func(None)
            helper_emit()
            return {"status": "ok"}

        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            with patch("backtest.engine_batch_worker._ensure_batch_worker_runtime") as ensure_mock:
                with patch("backtest.engine_batch_worker.backtest_one_stock", side_effect=_fake_backtest_one_stock):
                    result = engine_batch_worker_module._run_batch_single_stock_worker(
                        "000001.SZ",
                        "strategy_library.generated.alpha",
                        None,
                    )

        ensure_mock.assert_called_once_with("strategy_library.generated.alpha", None)
        assert result == {"status": "ok"}
        messages = [str(item.message) for item in captured]
        assert "strategy warning" not in messages
        assert "helper warning" in messages
    finally:
        engine_batch_worker_module._set_worker_runtime(old_runtime)


def test_cleanup_output_root_removes_managed_artifacts_only(tmp_path):
    output_dir = tmp_path / "multi_strategy"
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "summary.csv").write_text("module\nalpha\n", encoding="utf-8")
    (output_dir / "_work").mkdir()
    (output_dir / "_work" / "temp.txt").write_text("temp", encoding="utf-8")
    (output_dir / "old_dir").mkdir()
    (output_dir / "old_dir" / "artifact.txt").write_text("artifact", encoding="utf-8")
    (output_dir / "notes.txt").write_text("notes", encoding="utf-8")

    _cleanup_output_root(output_dir, keep_names={"summary.csv"})

    assert sorted(path.name for path in output_dir.iterdir()) == ["notes.txt", "old_dir", "summary.csv"]
    assert (output_dir / "old_dir" / "artifact.txt").read_text(encoding="utf-8") == "artifact"


def test_validate_batch_output_dir_rejects_non_batch_existing_dir(tmp_path):
    output_dir = tmp_path / "ordinary"
    output_dir.mkdir()
    (output_dir / "notes.txt").write_text("notes", encoding="utf-8")

    with pytest.raises(ValueError, match="疑似非批量回测输出目录"):
        _validate_batch_output_dir(output_dir)


def test_validate_batch_output_dir_allows_multi_strategy_named_dir(tmp_path):
    output_dir = tmp_path / "multi_strategy_manual"
    output_dir.mkdir()
    (output_dir / "notes.txt").write_text("notes", encoding="utf-8")

    assert _validate_batch_output_dir(output_dir) == output_dir.resolve()


