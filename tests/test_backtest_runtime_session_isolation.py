from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

import backtest.engine_batch_worker as batch_worker
import backtest.netvalue.positions as netvalue_positions
import data.trade_calendar as trade_calendar
from backtest.context import create_backtest_context
from backtest.metrics.engine_metrics import backtest_results
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.trade_state_machine import _apply_trade_state_machine_py
from config import apply_config_overrides, get_config
from core.runtime_flags import RuntimeFlags, get_runtime_flags
from core.logging import tag_print


pytestmark = pytest.mark.unit


def _context(*, state_machine_jit: bool):
    cfg = SimpleNamespace(
        performance=SimpleNamespace(
            state_machine_jit=state_machine_jit,
            net_value_jit=True,
        ),
    )
    policy = SimpleNamespace(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    return create_backtest_context(
        cfg=cfg,
        spec=None,
        execution_policy=policy,
    )


def _price_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-02", periods=4, freq="D"),
            "open": [10.0, 10.5, 11.0, 11.5],
            "close": [10.2, 10.7, 11.2, 11.7],
            "direction": ["buy", "", "sell", ""],
        }
    )


def test_interleaved_contexts_resolve_state_machine_jit_from_their_own_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    jit_context = _context(state_machine_jit=True)
    python_context = _context(state_machine_jit=False)
    jit_calls: list[bool] = []

    def _fake_jit(buy_raw, sell_raw, shift_t1_sell, allow_terminal_buy):
        jit_calls.append(True)
        return _apply_trade_state_machine_py(
            buy_raw,
            sell_raw,
            print_on_shift=False,
            shift_t1_sell=shift_t1_sell,
            allow_terminal_buy=allow_terminal_buy,
            return_stats=True,
        )

    monkeypatch.setattr(jit_context.trade_state_runtime, "get_state_machine_jit", lambda: _fake_jit)
    monkeypatch.setattr(
        python_context.trade_state_runtime,
        "get_state_machine_jit",
        lambda: pytest.fail("disabled session must not resolve the JIT implementation"),
    )

    summaries = []
    for ctx in (jit_context, python_context, jit_context):
        summary, _trades, _equity = backtest_results(
            _price_frame(),
            execution_policy=ctx.execution_policy,
            return_details=False,
            cfg=ctx.cfg,
            trade_state_runtime=ctx.trade_state_runtime,
        )
        summaries.append(summary)

    assert summaries[0] == summaries[1] == summaries[2]
    assert len(jit_calls) == 2
    assert jit_context.trade_state_runtime is not python_context.trade_state_runtime


def test_calendar_and_netvalue_warning_state_is_owned_by_each_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_context = _context(state_machine_jit=True)
    second_context = _context(state_machine_jit=False)
    trade_days = tuple(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]))

    with patch("data.trade_calendar._resolve_tushare_runtime", return_value=("", "")), patch(
        "data.trade_calendar._cached_trade_days", return_value=trade_days
    ), patch("builtins.print") as print_mock:
        for ctx in (first_context, first_context, second_context, first_context):
            trade_calendar.compute_trade_date_offset(
                "20240103",
                "20240103",
                2,
                allow_clamp=True,
                offset_clamp_log=True,
                cfg=None,
                calendar_cache=ctx.trade_calendar_cache,
            )

    assert print_mock.call_count == 2
    assert first_context.trade_calendar_cache is not second_context.trade_calendar_cache

    warnings: list[str] = []
    monkeypatch.setattr(netvalue_positions, "log_warn", lambda message, *args: warnings.append(str(message)))
    monkeypatch.setattr("core.returns_calculator._get_par_jit", lambda: None)
    signal_close_policy = SimpleNamespace(
        buy_timing="signal_close",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    for ctx in (first_context, first_context, second_context, first_context):
        netvalue_positions.add_position_and_returns_close_auto(
            _price_frame(),
            execution_policy=signal_close_policy,
            cfg=ctx.cfg,
            runtime=ctx.net_value_runtime,
        )

    assert len(warnings) == 2
    assert first_context.net_value_runtime is not second_context.net_value_runtime


def test_close_accounting_merge_uses_each_session_netvalue_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_context = _context(state_machine_jit=True)
    second_context = _context(state_machine_jit=False)
    cfg = apply_config_overrides(
        get_config(),
        {
            "performance.net_value_jit": True,
            "run.quiet": True,
        },
    )
    policy = SimpleNamespace(
        buy_timing="signal_close",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    risk_cfg = SimpleNamespace(enabled=False)
    spec = SimpleNamespace(portfolio_num_i=1, portfolio_num_j=1)
    frame = _price_frame().assign(
        stock_code="AAA.SZ",
        high=lambda value: value["close"],
        low=lambda value: value["open"],
        volume=1000.0,
    )
    trade_days = frame["trade_date"].tolist()
    warnings: list[str] = []
    monkeypatch.setattr(netvalue_positions, "log_warn", lambda message, *args: warnings.append(str(message)))

    for ctx in (first_context, first_context, second_context, first_context):
        result = merge_net_value_result_from_trading_dfs(
            {"df_1_1": frame},
            accounting_mode="close",
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
            net_value_runtime=ctx.net_value_runtime,
        )
        assert not result.merged_df.empty

    assert len(warnings) == 2


def test_loky_worker_rebuilds_session_runtime_when_run_token_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    previous_runtime = batch_worker._WORKER_RUNTIME
    strategy = SimpleNamespace(trade_function=lambda frame: frame)
    cfg = SimpleNamespace(backtest=SimpleNamespace(offset_days=0))
    try:
        batch_worker._set_worker_runtime(batch_worker.BatchWorkerRuntime(params={}))
        batch_worker._init_batch_worker(
            "20240101",
            "20240131",
            None,
            False,
            False,
            True,
            SimpleNamespace(),
            None,
            True,
            False,
            cfg,
            None,
            None,
        )
        monkeypatch.setattr(batch_worker, "load_strategy_cached", lambda module: strategy)
        reset_calls: list[object] = []
        monkeypatch.setattr(batch_worker, "reset_all", lambda **kwargs: reset_calls.append(kwargs))

        batch_worker._ensure_batch_worker_runtime(
            "strategy.alpha",
            SimpleNamespace(),
            session_token="run-a",
        )
        first_params = batch_worker._require_batch_worker_params()
        first_trade_runtime = first_params["trade_state_runtime"]
        first_calendar_cache = first_params["trade_calendar_cache"]

        batch_worker._ensure_batch_worker_runtime(
            "strategy.alpha",
            SimpleNamespace(),
            session_token="run-a",
        )
        assert batch_worker._require_batch_worker_params()["trade_state_runtime"] is first_trade_runtime

        batch_worker._ensure_batch_worker_runtime(
            "strategy.alpha",
            SimpleNamespace(),
            session_token="run-b",
        )
        second_params = batch_worker._require_batch_worker_params()

        assert second_params["trade_state_runtime"] is not first_trade_runtime
        assert second_params["trade_calendar_cache"] is not first_calendar_cache
        assert batch_worker._get_worker_runtime().session_token == "run-b"
        assert reset_calls == [{"strategy": strategy, "clear_strategy_cache": True}]
    finally:
        batch_worker._set_worker_runtime(previous_runtime)


def test_batch_worker_runtime_flags_are_bound_and_restored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: list[RuntimeFlags] = []
    outer = get_runtime_flags()

    def fake_backtest_one_stock(*args, **kwargs):
        observed.append(get_runtime_flags())
        return None

    monkeypatch.setattr(batch_worker, "backtest_one_stock", fake_backtest_one_stock)

    result = batch_worker._run_batch_single_stock(
        "AAA.SZ",
        "20240101",
        "20240131",
        lambda frame: frame,
        compute_metrics=False,
        return_payload=False,
        return_status=False,
        runtime_flags=RuntimeFlags(quiet=True, tag_log_path="run-a.log"),
    )

    assert result is None
    assert observed == [RuntimeFlags(quiet=True, tag_log_path="run-a.log")]
    assert get_runtime_flags() == outer


def test_thread_workers_route_tag_logs_to_their_own_session(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    def fake_backtest_one_stock(stock_code, *args, **kwargs):
        tag_print(f"[WARN] marker-{stock_code}")
        return None

    monkeypatch.setattr(batch_worker, "backtest_one_stock", fake_backtest_one_stock)

    def run_worker(stock_code: str) -> None:
        batch_worker._run_batch_single_stock(
            stock_code,
            "20240101",
            "20240131",
            lambda frame: frame,
            compute_metrics=False,
            return_payload=False,
            return_status=False,
            runtime_flags=RuntimeFlags(
                quiet=True,
                tag_log_path=str(tmp_path / f"{stock_code}.log"),
            ),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(run_worker, ("AAA", "BBB")))

    alpha_log = (tmp_path / "AAA.log").read_text(encoding="utf-8")
    beta_log = (tmp_path / "BBB.log").read_text(encoding="utf-8")
    assert "marker-AAA" in alpha_log and "marker-BBB" not in alpha_log
    assert "marker-BBB" in beta_log and "marker-AAA" not in beta_log
