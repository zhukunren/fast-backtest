"""Shared builders for batch session and worker-runtime tests."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import backtest.engine_batch_worker as engine_batch_worker_module

ROOT = Path(__file__).resolve().parents[1]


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
