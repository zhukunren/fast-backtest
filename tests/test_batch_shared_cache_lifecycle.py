from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

import backtest.engine_batch as engine_batch_module
from backtest.context import create_backtest_context
from backtest.engine_batch import run_backtest_all_stocks
from backtest.engine_batch_collect import BatchSharedCacheOwner
from tests_support.batch_session_cache_support import (
    _make_cfg,
    _make_market_rank_spec,
    _make_policy,
    _make_spec,
)


class _CleanupSpyCache:
    requires_thread_backend = False

    def __init__(self, *, cleanup_error: Exception | None = None) -> None:
        self.cleanup_calls = 0
        self.cleanup_error = cleanup_error

    def __len__(self) -> int:
        return 1

    def signature(self) -> tuple[tuple[str, str], ...]:
        return (("AAA.SZ", "cache-signature"),)

    def slice_df(
        self,
        stock_code: str,
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        del start_date, end_date
        return pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "stock_code": [stock_code],
                "open": [1.0],
                "high": [1.0],
                "low": [1.0],
                "close": [1.0],
                "volume": [100.0],
            }
        )

    def cleanup(self) -> None:
        self.cleanup_calls += 1
        if self.cleanup_error is not None:
            raise self.cleanup_error


class _MarketRankFailure(RuntimeError):
    pass


class _ParallelFailure(RuntimeError):
    pass


def _make_context(
    *,
    owned_source_cache: bool,
    price_cache: object | None = None,
    market_rank: bool = False,
    n_jobs: int = 1,
):
    cfg = _make_cfg()
    cfg.joblib.n_jobs = n_jobs
    cfg.performance = SimpleNamespace(source_off_preload=owned_source_cache)
    spec = _make_market_rank_spec() if market_rank else _make_spec()
    strategy = (
        SimpleNamespace(
            build_market_features=lambda frame: pd.DataFrame(
                {
                    "trade_date": frame["trade_date"],
                    "stock_code": frame["stock_code"],
                    "score": frame["close"],
                }
            )
        )
        if market_rank
        else SimpleNamespace()
    )
    return create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=_make_policy(),
        risk_cfg=None,
        price_cache=price_cache,
        stock_code_list=("AAA.SZ",),
        strategy=strategy,
    )


def _patch_internal_cache_builder(
    monkeypatch: pytest.MonkeyPatch,
    cache: _CleanupSpyCache,
) -> None:
    monkeypatch.setattr(
        "data.shared_price_preload.build_shared_price_frame_cache_from_mysql",
        lambda *args, **kwargs: cache,
    )


def _patch_serial_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        engine_batch_module,
        "_run_serial_batch_results",
        lambda **kwargs: [{"stock_code": "AAA.SZ", "_t_read_sec": 0.0}],
    )


def _run(ctx):
    return run_backtest_all_stocks(
        "20240102",
        "20240103",
        trade_func=lambda frame: frame,
        execution_policy=ctx.execution_policy,
        compute_metrics_override=False,
        ctx=ctx,
    )


def test_cache_owner_replacement_cleans_each_cache_exactly_once() -> None:
    first = _CleanupSpyCache()
    second = _CleanupSpyCache()
    owner = BatchSharedCacheOwner()

    owner.replace(first, stage="first")
    owner.replace(second, stage="second")
    owner.close(stage="done")
    owner.close(stage="already_closed")

    assert first.cleanup_calls == 1
    assert second.cleanup_calls == 1


def test_panel_cache_rebuild_releases_previous_before_allocating_replacement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    previous = _CleanupSpyCache()
    replacement = _CleanupSpyCache()
    owner = BatchSharedCacheOwner()
    owner.replace(previous, stage="initial")

    class _FakeSharedPriceFrameCache:
        @classmethod
        def from_frames(cls, frames_by_stock):
            assert frames_by_stock
            assert previous.cleanup_calls == 1
            return replacement

    monkeypatch.setattr(
        "core.caching.shared_price_cache.SharedPriceFrameCache",
        _FakeSharedPriceFrameCache,
    )
    monkeypatch.setattr(
        engine_batch_module,
        "adapt_batch_price_cache",
        lambda cache, **kwargs: cache,
    )
    monkeypatch.setattr(engine_batch_module, "_panel_shared_cache_enabled", lambda cfg: True)

    adapted = engine_batch_module._adapt_panel_price_cache(
        {"AAA.SZ": pd.DataFrame()},
        start_date="20240102",
        end_date="20240103",
        n_jobs=2,
        cfg=SimpleNamespace(),
        cache_owner=owner,
    )

    assert adapted is replacement
    assert replacement.cleanup_calls == 0
    owner.close(stage="done")
    assert replacement.cleanup_calls == 1


def test_panel_cache_rebuild_releases_previous_when_replacement_is_not_shared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    previous = _CleanupSpyCache()
    owner = BatchSharedCacheOwner()
    owner.replace(previous, stage="initial")
    frames_by_stock = {"AAA.SZ": pd.DataFrame()}

    monkeypatch.setattr(engine_batch_module, "_panel_shared_cache_enabled", lambda cfg: False)
    monkeypatch.setattr(
        engine_batch_module,
        "adapt_batch_price_cache",
        lambda cache, **kwargs: cache,
    )

    adapted = engine_batch_module._adapt_panel_price_cache(
        frames_by_stock,
        start_date="20240102",
        end_date="20240103",
        n_jobs=2,
        cfg=SimpleNamespace(),
        cache_owner=owner,
    )

    assert adapted is frames_by_stock
    assert previous.cleanup_calls == 1


def test_owned_source_cache_is_cleaned_once_after_normal_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = _CleanupSpyCache()
    ctx = _make_context(owned_source_cache=True)
    _patch_internal_cache_builder(monkeypatch, cache)
    _patch_serial_result(monkeypatch)

    result = _run(ctx)

    assert [row["stock_code"] for row in result.summaries] == ["AAA.SZ"]
    assert cache.cleanup_calls == 1


def test_owned_market_rank_cache_is_cleaned_when_rank_build_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = _CleanupSpyCache()
    ctx = _make_context(owned_source_cache=False, market_rank=True)
    failure = _MarketRankFailure("rank failed")
    _patch_internal_cache_builder(monkeypatch, cache)

    def _raise_rank_failure(**kwargs):
        raise failure

    monkeypatch.setattr(
        "backtest.market_rank.build_market_rank_store",
        _raise_rank_failure,
    )

    with pytest.raises(_MarketRankFailure) as caught:
        _run(ctx)

    assert caught.value is failure
    assert cache.cleanup_calls == 1


def test_owned_cache_is_cleaned_when_parallel_generator_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = _CleanupSpyCache()
    ctx = _make_context(owned_source_cache=True, n_jobs=2)
    failure = _ParallelFailure("parallel iteration failed")
    _patch_internal_cache_builder(monkeypatch, cache)

    def _late_failure():
        if False:
            yield None
        raise failure

    monkeypatch.setattr(
        engine_batch_module,
        "_run_parallel_results_with_fallback",
        lambda *args, **kwargs: _late_failure(),
    )

    with pytest.raises(_ParallelFailure) as caught:
        _run(ctx)

    assert caught.value is failure
    assert cache.cleanup_calls == 1


def test_cleanup_failure_warns_without_replacing_normal_result(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cache = _CleanupSpyCache(cleanup_error=OSError("cleanup failed"))
    ctx = _make_context(owned_source_cache=True)
    _patch_internal_cache_builder(monkeypatch, cache)
    _patch_serial_result(monkeypatch)

    result = _run(ctx)
    output = capsys.readouterr().out

    assert [row["stock_code"] for row in result.summaries] == ["AAA.SZ"]
    assert cache.cleanup_calls == 1
    assert "[BATCH_SHARED_CACHE_CLEANUP_FAILED]" in output
    assert "error_type=OSError" in output
    assert "primary_error_type=none" in output


def test_cleanup_failure_preserves_business_exception(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cache = _CleanupSpyCache(cleanup_error=OSError("cleanup failed"))
    ctx = _make_context(owned_source_cache=False, market_rank=True)
    failure = _MarketRankFailure("rank failed")
    _patch_internal_cache_builder(monkeypatch, cache)

    def _raise_rank_failure(**kwargs):
        raise failure

    monkeypatch.setattr(
        "backtest.market_rank.build_market_rank_store",
        _raise_rank_failure,
    )

    with pytest.raises(_MarketRankFailure) as caught:
        _run(ctx)
    output = capsys.readouterr().out

    assert caught.value is failure
    assert cache.cleanup_calls == 1
    assert "[BATCH_SHARED_CACHE_CLEANUP_FAILED]" in output
    assert "primary_error_type=_MarketRankFailure" in output


def test_cleanup_warning_failure_preserves_business_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = _CleanupSpyCache(cleanup_error=OSError("cleanup failed"))
    ctx = _make_context(owned_source_cache=False, market_rank=True)
    failure = _MarketRankFailure("rank failed")
    _patch_internal_cache_builder(monkeypatch, cache)

    def _raise_rank_failure(**kwargs):
        raise failure

    def _raise_warning_failure(*args, **kwargs):
        raise BrokenPipeError("warning output failed")

    monkeypatch.setattr(
        "backtest.market_rank.build_market_rank_store",
        _raise_rank_failure,
    )
    monkeypatch.setattr(
        "backtest.engine_batch_collect.log_warn",
        _raise_warning_failure,
    )

    with pytest.raises(_MarketRankFailure) as caught:
        _run(ctx)

    assert caught.value is failure
    assert cache.cleanup_calls == 1


def test_external_cache_is_never_cleaned_by_batch_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = _CleanupSpyCache()
    ctx = _make_context(
        owned_source_cache=False,
        price_cache=cache,
    )
    _patch_serial_result(monkeypatch)

    result = _run(ctx)

    assert [row["stock_code"] for row in result.summaries] == ["AAA.SZ"]
    assert cache.cleanup_calls == 0
