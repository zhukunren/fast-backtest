from __future__ import annotations

from contextlib import contextmanager
from importlib import import_module
from types import SimpleNamespace

import pytest

import app
from app import backtest_session_service as sessions
from app.runtime_request import SessionRequest
from config import apply_config_overrides, get_config
from core.caching.plan_cache import ExecutionCache
from web import execution

pytestmark = pytest.mark.unit


def test_cli_resolves_one_request_and_uses_the_declared_session_contract(monkeypatch):
    cfg = get_config(reload=True)
    calls = []

    class Session:
        @property
        def __signature__(self):
            pytest.fail("CLI must use the declared session contract")

        def __call__(self, request, *, raw_print, print_summary):
            assert isinstance(request, SessionRequest)
            assert request.config is not cfg
            assert request.config == cfg
            assert print_summary is True
            calls.append(request)
            return SimpleNamespace(ctx=SimpleNamespace(meta={"status": "completed"}), result=object())

    monkeypatch.setattr(
        app,
        "_load_run_application_deps",
        lambda: (lambda: cfg, Session(), lambda meta: meta["status"], lambda meta: ""),
    )
    assert app.run_application() == 0
    assert len(calls) == 1


def test_web_resolves_config_once_and_keeps_isolated_descriptor_alive_through_session(monkeypatch):
    cfg = get_config(reload=True)
    descriptors = SimpleNamespace(strategy=object())
    configs, requests, events = [], [], []

    def resolve(base, overrides):
        configs.append(apply_config_overrides(base, overrides))
        return configs[-1]

    @contextmanager
    def port(resolved):
        assert resolved is configs[0]
        assert resolved.strategy.module == "strategy_library.generated.test_owner"
        events.append("open")
        try:
            yield descriptors
        finally:
            events.append("close")

    def run(request, *, runtime_host, raw_print, print_summary):
        assert isinstance(request, SessionRequest)
        assert events == ["open"]
        assert request.descriptor is descriptors
        assert request.strategy is descriptors.strategy
        assert request.stock_code_list == ("AAA.SZ",)
        assert request.config == configs[0]
        assert runtime_host is host
        requests.append(request)
        return SimpleNamespace(result=None, ctx=SimpleNamespace(meta={"extra": {"status": "failed"}}))

    host = object()
    monkeypatch.setattr(execution, "apply_config_overrides", resolve)
    monkeypatch.setattr(execution, "_execution_port", port)
    monkeypatch.setattr(execution, "run_backtest_session", run)
    execution.execute_web_backtest(
        base_cfg=cfg,
        overrides={"strategy.module": "strategy_library.generated.test_owner"},
        stock_code_list=("AAA.SZ",),
        runtime_host=host,
    )
    assert len(configs) == len(requests) == 1
    assert events == ["open", "close"]
    assert cfg.strategy.module != configs[0].strategy.module


@pytest.mark.parametrize("fail", [False, True])
def test_diagnostic_rerun_owns_an_isolated_host_and_closes_it(fail, monkeypatch):
    cfg = get_config(reload=True)
    events = []
    host = SimpleNamespace(close=lambda: events.append("close"))
    monkeypatch.setattr(sessions, "RuntimeHost", lambda: host)

    def run(request, *, runtime_host, raw_print, print_summary, engine_catalog):
        assert engine_catalog is None
        assert isinstance(request, SessionRequest)
        assert request.config.backtest.start_time == "20250102"
        assert runtime_host is host
        assert print_summary is False
        events.append("run")
        if fail:
            raise ValueError("diagnostic failed")
        return "complete"

    monkeypatch.setattr(sessions, "run_backtest_session", run)
    if fail:
        with pytest.raises(ValueError, match="diagnostic failed"):
            sessions._run_diagnostic_session(cfg=cfg, overrides={"backtest.start_time": "20250102"})
    else:
        assert sessions._run_diagnostic_session(cfg=cfg, overrides={"backtest.start_time": "20250102"}) == "complete"
    assert events == ["run", "close"]


@pytest.mark.parametrize(
    "module,retired",
    [
        ("app.backtest_session_service", "run_backtest_session_with_overrides"),
        ("backtest.orchestration", "run_backtest"),
        ("backtest.context", "create_backtest_context"),
        ("backtest.engine_batch_cache", "restore_cached_batch"),
        ("core.caching", "FeatureCacheKey"),
        ("core.caching", "SignalCacheKey"),
        ("core.caching", "PanelSnapshotKey"),
    ],
)
def test_retired_production_adapters_are_not_exported(module, retired):
    assert not hasattr(import_module(module), retired)


def test_execution_cache_has_only_complete_node_identity_entries():
    cache = ExecutionCache()
    for retired in ("get_features", "put_features", "get_signal", "put_signal"):
        assert not hasattr(cache, retired)
    with pytest.raises(TypeError, match="NodeCacheKey"):
        cache.get_or_compute_node(object(), lambda: pytest.fail("incomplete identity executed"))
