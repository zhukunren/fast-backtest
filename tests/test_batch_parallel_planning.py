from __future__ import annotations

import builtins
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.context import create_backtest_context
from backtest.engine_batch import (
    _build_loky_parallel_kwargs,
    _build_single_stock_run_kwargs,
    _init_batch_worker,
    _run_parallel_results_with_fallback,
    run_backtest_all_stocks,
)
from backtest.engine_batch_collect import BatchResultAccumulator, _unique_warmup_shortfalls
from backtest.engine_batch_support import (
    BatchBackendPolicy,
    _build_batch_plan,
    _normalize_parallel_backend_name,
)
from backtest.engine_one_stock_data import _read_price_df
from core.caching.shared_price_cache import SharedPriceFrameCache
from tests_support.batch_session_cache_support import (
    _make_cfg,
    _make_market_rank_spec,
    _make_policy,
    _make_spec,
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
    from backtest.pipeline_result import BatchBacktestResult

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
    from backtest.pipeline_result import BatchBacktestResult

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
