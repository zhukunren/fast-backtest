from __future__ import annotations

import warnings
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

import backtest.engine_batch_worker as engine_batch_worker_module
import config.app_config as app_config_module
from backtest.context import create_backtest_context
from backtest.engine_batch import (
    _WorkerSharedPriceCacheProxy,
    _build_parallel_worker_cfg,
    _ensure_batch_worker_runtime,
    _init_batch_worker,
    _worker_df_cache_limit,
    run_backtest_all_stocks,
)
from backtest.engine_batch_support import (
    adapt_batch_price_cache,
)
from backtest.result import CurveMetrics
from config import get_config
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_risk_config, get_strategy_runtime_specs, get_strategy_spec
from tests_support.batch_session_cache_support import (
    ROOT,
    _make_cfg,
    _make_policy,
    _make_spec,
    _set_worker_runtime,
    _worker_runtime,
)
from tests_support.run_result_factory import curve_result
from tools.multi_strategy_backtest import (
    _build_strategy_cfg,
    _cleanup_output_root,
    _normalize_strategy_target,
    _parse_cli_options,
    _select_targets,
    _select_targets_in_dir,
    _suppress_strategy_module_warnings,
    _validate_batch_output_dir,
    run_one,
)


def _fake_curve_result(
    *,
    final_net_value: float,
    max_drawdown: float,
    trade_count: int,
    win_rate: float,
    avg_trade_return: float = 0.0,
    signal_stock_count: int = 0,
):
    return curve_result(
        equity_curve=pd.DataFrame({"sum_net_value": [final_net_value]}),
        metrics=CurveMetrics(
            final_net_value=final_net_value,
            max_drawdown=max_drawdown,
            actual_segment_trade_count=trade_count,
            actual_segment_avg_trade_return=avg_trade_return,
            actual_segment_win_rate=win_rate,
        ),
        signal_stock_count=signal_stock_count,
    )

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
    def base_trade_func(df):
        return df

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
    def base_trade_func(df):
        return ("base", df)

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
    fake_result = _fake_curve_result(
        final_net_value=1.12,
        max_drawdown=0.08,
        trade_count=5,
        win_rate=0.6,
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
                            "tools.multi_strategy_backtest.run_backtest",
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
    fake_result = _fake_curve_result(
        final_net_value=1.08,
        max_drawdown=0.04,
        trade_count=3,
        win_rate=2 / 3,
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
                        "tools.multi_strategy_backtest.run_backtest",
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
                with patch("tools.multi_strategy_backtest.run_backtest") as run_mock:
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
    fake_result = _fake_curve_result(
        final_net_value=1.03,
        max_drawdown=0.01,
        trade_count=1,
        win_rate=1.0,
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
                    "tools.multi_strategy_backtest.run_backtest",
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
    fake_result = _fake_curve_result(
        final_net_value=1.05,
        max_drawdown=0.03,
        signal_stock_count=7,
        trade_count=2,
        avg_trade_return=0.01,
        win_rate=0.5,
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
                    "tools.multi_strategy_backtest.run_backtest",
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

        ensure_mock.assert_called_once_with(
            "strategy_library.generated.alpha",
            None,
            session_token=None,
        )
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
