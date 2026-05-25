from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.session_engine_selector as selector


pytestmark = pytest.mark.unit


def _make_ctx() -> SimpleNamespace:
    return SimpleNamespace(
        cfg=SimpleNamespace(
            backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        ),
        run_id="selector_run",
        logger=logging.getLogger("test_session_engine_selector"),
        runtime_cache=SimpleNamespace(),
    )


def test_resolve_session_engine_defaults_to_v2() -> None:
    engine = selector.resolve_session_engine(None)

    assert isinstance(engine, selector.V2SessionEngine)
    assert engine.name == "v2"


def test_resolve_session_engine_returns_v1_for_explicit_rollback() -> None:
    engine = selector.resolve_session_engine("v1")

    assert isinstance(engine, selector.V1SessionEngine)
    assert engine.name == "v1"


def test_resolve_session_engine_returns_v2_for_opt_in() -> None:
    engine = selector.resolve_session_engine("v2")

    assert isinstance(engine, selector.V2SessionEngine)
    assert engine.name == "v2"


def test_v1_session_engine_delegates_to_existing_portfolio_runner(monkeypatch) -> None:
    calls: list[dict[str, object]] = []
    expected = object()

    def _fake_run_portfolio_backtest_result(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return expected

    monkeypatch.setattr(selector, "run_portfolio_backtest_result", _fake_run_portfolio_backtest_result)
    ctx = _make_ctx()
    strategy = SimpleNamespace(trade_function=lambda df: df)
    spec = SimpleNamespace(top_n=3)
    execution_policy = SimpleNamespace(name="policy")
    risk_cfg = SimpleNamespace(enabled=False)

    got = selector.V1SessionEngine().run(
        ctx,
        strategy,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
    )

    assert got is expected
    assert calls[0]["args"] == ("20240101", "20240131")
    assert calls[0]["kwargs"]["trade_func"] is strategy.trade_function
    assert calls[0]["kwargs"]["cfg"] is ctx.cfg
    assert calls[0]["kwargs"]["spec"] is spec
    assert calls[0]["kwargs"]["execution_policy"] is execution_policy
    assert calls[0]["kwargs"]["risk_cfg"] is risk_cfg
    assert calls[0]["kwargs"]["runtime_cache"] is ctx.runtime_cache
    assert calls[0]["kwargs"]["strategy"] is strategy


def test_v2_session_engine_delegates_to_native_v2_runner(monkeypatch) -> None:
    calls: list[dict[str, object]] = []
    expected = object()

    def _fake_run_engine_v2_session(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return expected

    monkeypatch.setattr(selector, "run_engine_v2_session", _fake_run_engine_v2_session)
    ctx = _make_ctx()
    strategy = SimpleNamespace(trade_function=lambda df: df)
    spec = SimpleNamespace(top_n=3)
    execution_policy = SimpleNamespace(name="policy")
    risk_cfg = SimpleNamespace(enabled=False)

    got = selector.V2SessionEngine().run(
        ctx,
        strategy,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
    )

    assert got is expected
    assert calls[0]["args"] == (ctx, strategy)
    assert calls[0]["kwargs"] == {
        "spec": spec,
        "execution_policy": execution_policy,
        "risk_cfg": risk_cfg,
    }
