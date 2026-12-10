from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from backtest import trade_state_machine
from backtest.netvalue import positions
from core.market import returns as returns_calculator
from core.numerics import jit_dispatch
from web import runtime_jit


@pytest.mark.parametrize("available", [True, False])
def test_web_jit_shares_even_unavailable_kernels_without_replacing_methods(monkeypatch, available):
    monkeypatch.setattr(jit_dispatch, "_shared_dispatchers", None)
    monkeypatch.setattr(returns_calculator, "_NUMBA_JIT_RESOLVED", False)
    monkeypatch.setattr(returns_calculator, "_par_jit", None)
    original_njit = object()
    monkeypatch.setitem(sys.modules, "numba", SimpleNamespace(njit=original_njit))
    calls = {"close": [], "state": [], "returns": []}
    dispatchers = {name: object() if available else None for name in calls}

    def factory(name):
        def compile_kernel(disk_cache):
            assert sys.modules["numba"].njit is original_njit
            calls[name].append(disk_cache)
            return dispatchers[name]

        return compile_kernel

    monkeypatch.setattr(positions, "compile_close_return_jit", factory("close"))
    monkeypatch.setattr(trade_state_machine, "_compile_trade_state_jit", factory("state"))
    monkeypatch.setattr(returns_calculator, "_compile_par_jit", factory("returns"))
    close_getter = positions.NetValueRuntime.get_close_return_jit
    state_getter = trade_state_machine.TradeStateRuntime.get_state_machine_jit
    returns_getter = returns_calculator._get_par_jit

    runtime_jit.install_shared_jit_dispatchers()
    runtime_jit.install_shared_jit_dispatchers()
    assert positions.NetValueRuntime.get_close_return_jit is close_getter
    assert trade_state_machine.TradeStateRuntime.get_state_machine_jit is state_getter
    assert returns_calculator._get_par_jit is returns_getter
    assert not any(calls.values())

    def run(_):
        return (
            positions.create_net_value_runtime().get_close_return_jit(),
            trade_state_machine.TradeStateRuntime().get_state_machine_jit(),
            returns_calculator._get_par_jit(),
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(run, range(12)):
            assert result == (dispatchers["close"], dispatchers["state"], dispatchers["returns"])
    assert calls == {"close": [False], "state": [False], "returns": [False]}


def test_cli_jit_preserves_local_runtime_caches(monkeypatch):
    monkeypatch.setattr(jit_dispatch, "_shared_dispatchers", None)
    cache_options = []

    def compile_kernel(disk_cache):
        cache_options.append(disk_cache)
        return object()

    monkeypatch.setattr(positions, "compile_close_return_jit", compile_kernel)
    first = positions.create_net_value_runtime()
    second = positions.create_net_value_runtime()
    assert first.get_close_return_jit() is first.get_close_return_jit()
    assert first.get_close_return_jit() is not second.get_close_return_jit()
    assert cache_options == [True, True]
