from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from app.runtime_request import SessionRequest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.backtest_session_service as session_service
from app.runtime import RunPreparation, RuntimeContext
from config import get_session_config
from core.runtime.events import JsonlRunEventLogger
from tests_support.run_result_factory import curve_result

pytestmark = pytest.mark.integration


def _make_cfg() -> SimpleNamespace:
    return SimpleNamespace(
        run=SimpleNamespace(quiet=True), backtest=SimpleNamespace(start_time="20240101", end_time="20240131")
    )


def _make_ctx(cfg: SimpleNamespace) -> RuntimeContext:
    return RuntimeContext(
        _inputs=RunPreparation(cfg=cfg),
        start_ts=time.time() - 1.0,
        run_id="session_run",
        output_root=None,
        run_meta_dir=Path("output/run_meta"),
        tag_log_path=Path("output/logs/backtest_session_run.log"),
        logger=logging.getLogger("test_backtest_session_service"),
        raw_print=lambda *args, **kwargs: None,
        warn_collector=SimpleNamespace(emit_summary=lambda raw_print: None),
        meta=None,
        event_logger=None,
    )


class _BootstrapStub:
    def __init__(self, ctx: SimpleNamespace, strategy, spec, risk_cfg, execution_policy) -> None:
        self.ctx = ctx
        self.strategy = strategy
        self.spec = spec
        self.risk_cfg = risk_cfg
        self.execution_policy = execution_policy
        self.ctx.preparation.strategy_descriptor = (
            None if strategy is None else SimpleNamespace(strategy=strategy, plan=object())
        )

    def build_runtime(self, cfg, *, raw_print, warn_collector, run_id=None, output_root=None):
        _ = raw_print, warn_collector, run_id, output_root
        self.ctx.preparation.cfg = cfg
        return self.ctx

    def log_execution_policy(self, ctx):
        _ = ctx
        return self.execution_policy

    def validate_and_log_config(self, ctx):
        _ = ctx
        return True

    def log_run_start(self, ctx):
        _ = ctx

    def clear_outputs_if_needed(self, ctx):
        _ = ctx

    def load_strategy_or_fail(self, ctx, *, reload_module=True):
        _ = ctx, reload_module
        return self.strategy

    def log_strategy_contract(self, ctx, strategy):
        _ = ctx, strategy
        return self.spec, self.risk_cfg


class _DiagnosticsStub:
    def __init__(self) -> None:
        self.ensure_meta = None
        self.meta_payload = None

    def collect_and_write(self, ctx, result, **kwargs):
        _ = ctx, result
        self.ensure_meta = kwargs["ensure_meta"]
        self.meta_payload = self.ensure_meta()


class _SummaryStub:
    def __init__(self) -> None:
        self.ensure_meta = None
        self.meta_payload = None

    def print_final_summary(self, ctx, result, *, ensure_meta=None):
        _ = ctx, result
        self.ensure_meta = ensure_meta
        self.meta_payload = ensure_meta() if ensure_meta is not None else None


def test_run_backtest_session_reuses_same_running_meta_callback(monkeypatch) -> None:
    cfg = _make_cfg()
    ctx = _make_ctx(cfg)
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel)
    spec = SimpleNamespace(top_n=3)
    risk_cfg = SimpleNamespace(enabled=False)
    execution_policy = SimpleNamespace(name="policy")
    bootstrap = _BootstrapStub(ctx, strategy, spec, risk_cfg, execution_policy)
    diagnostics = _DiagnosticsStub()
    summary = _SummaryStub()

    fake_result = curve_result(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]})
    )

    running_meta_calls: list[tuple[object, object]] = []

    def _fake_write_running_metadata(ctx_arg, *, strategy_meta, risk_cfg=None):
        running_meta_calls.append((strategy_meta, risk_cfg))
        return {"extra": {"status": "running"}}

    monkeypatch.setattr(session_service, "write_running_metadata", _fake_write_running_metadata)
    monkeypatch.setattr(
        session_service,
        "write_completed_metadata",
        lambda ctx_arg, *, result, strategy_meta=None, risk_cfg=None: {"duration_sec": 1.0},
    )
    monkeypatch.setattr(session_service, "run_prepared_backtest", lambda *args, **kwargs: fake_result)

    outcome = session_service.run_backtest_session(
        SessionRequest.from_config(cfg),
        raw_print=lambda *args, **kwargs: None,
        print_summary=True,
        bootstrap=bootstrap,
        summary=summary,
        diagnostics=diagnostics,
    )

    assert outcome.strategy is strategy
    assert outcome.result.payload is fake_result.payload
    assert diagnostics.ensure_meta is summary.ensure_meta
    assert diagnostics.meta_payload == {"extra": {"status": "running"}}
    assert summary.meta_payload == {"extra": {"status": "running"}}
    assert running_meta_calls == [(spec, risk_cfg), (spec, risk_cfg), (spec, risk_cfg)]


def test_run_backtest_session_binds_config_without_mutating_runtime_env(monkeypatch) -> None:
    cfg = _make_cfg()
    ctx = _make_ctx(cfg)
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel)
    bootstrap = _BootstrapStub(
        ctx,
        strategy=strategy,
        spec=SimpleNamespace(top_n=1),
        risk_cfg=SimpleNamespace(enabled=False),
        execution_policy=SimpleNamespace(name="policy"),
    )
    fake_result = curve_result(equity_curve=pd.DataFrame())
    seen: list[object] = []

    def _fake_run(*args, **kwargs):
        seen.append(get_session_config())
        assert os.environ["RUN_QUIET"] == "outer-quiet"
        assert os.environ["TAG_LOG_PATH"] == "outer-log"
        return fake_result

    monkeypatch.setattr(session_service, "write_running_metadata", lambda *args, **kwargs: {})
    monkeypatch.setattr(session_service, "write_completed_metadata", lambda *args, **kwargs: {"duration_sec": 0.0})
    monkeypatch.setattr(session_service, "run_prepared_backtest", _fake_run)
    monkeypatch.setenv("RUN_QUIET", "outer-quiet")
    monkeypatch.setenv("TAG_LOG_PATH", "outer-log")

    outcome = session_service.run_backtest_session(
        SessionRequest.from_config(cfg),
        raw_print=lambda *args, **kwargs: None,
        print_summary=False,
        bootstrap=bootstrap,
        summary=_SummaryStub(),
        diagnostics=_DiagnosticsStub(),
    )

    assert outcome.result.payload is fake_result.payload
    assert seen == [cfg]
    assert os.environ["RUN_QUIET"] == "outer-quiet"
    assert os.environ["TAG_LOG_PATH"] == "outer-log"


def test_run_backtest_session_returns_empty_outcome_on_validation_failure() -> None:
    cfg = _make_cfg()
    ctx = _make_ctx(cfg)
    bootstrap = _BootstrapStub(
        ctx,
        strategy=SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel),
        spec=SimpleNamespace(top_n=3),
        risk_cfg=SimpleNamespace(enabled=False),
        execution_policy=SimpleNamespace(name="policy"),
    )
    bootstrap.validate_and_log_config = lambda current_ctx: False

    outcome = session_service.run_backtest_session(
        SessionRequest.from_config(cfg),
        raw_print=lambda *args, **kwargs: None,
        print_summary=False,
        bootstrap=bootstrap,
        summary=_SummaryStub(),
        diagnostics=_DiagnosticsStub(),
    )

    assert outcome.ctx is ctx
    assert outcome.strategy is None
    assert outcome.result is None


def test_run_backtest_session_does_not_clear_outputs_when_strategy_load_fails() -> None:
    cfg = _make_cfg()
    ctx = _make_ctx(cfg)
    bootstrap = _BootstrapStub(
        ctx,
        strategy=None,
        spec=SimpleNamespace(top_n=3),
        risk_cfg=SimpleNamespace(enabled=False),
        execution_policy=SimpleNamespace(name="policy"),
    )
    clear_calls = []
    bootstrap.clear_outputs_if_needed = lambda current_ctx: clear_calls.append(current_ctx)

    outcome = session_service.run_backtest_session(
        SessionRequest.from_config(cfg),
        raw_print=lambda *args, **kwargs: None,
        print_summary=False,
        bootstrap=bootstrap,
        summary=_SummaryStub(),
        diagnostics=_DiagnosticsStub(),
    )

    assert outcome.ctx is ctx
    assert outcome.strategy is None
    assert outcome.result is None
    assert clear_calls == []


def test_run_backtest_session_fixed_rebalance_skips_strategy_load(monkeypatch) -> None:
    cfg = _make_cfg()
    from backtest.result import RebalanceExecutionArtifacts

    cfg.portfolio = SimpleNamespace(engine="fixed_rebalance")
    ctx = _make_ctx(cfg)
    bootstrap = _BootstrapStub(
        ctx, strategy=None, spec=None, risk_cfg=None, execution_policy=SimpleNamespace(name="policy")
    )
    clear_calls = []
    run_calls: list[dict[str, object]] = []
    fake_result = curve_result(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        engine_id="fixed_rebalance",
        execution=RebalanceExecutionArtifacts(*(pd.DataFrame() for _ in range(5))),
    )

    bootstrap.load_strategy_or_fail = lambda current_ctx: pytest.fail("fixed_rebalance should not load strategy")
    bootstrap.log_strategy_contract = lambda current_ctx, strategy: pytest.fail(
        "fixed_rebalance should not log a real strategy contract"
    )
    bootstrap.clear_outputs_if_needed = lambda current_ctx: clear_calls.append(current_ctx)

    monkeypatch.setattr(
        session_service,
        "write_running_metadata",
        lambda ctx_arg, *, strategy_meta, risk_cfg=None: {"extra": {"status": "running"}},
    )
    monkeypatch.setattr(
        session_service,
        "write_completed_metadata",
        lambda ctx_arg, *, result, strategy_meta=None, risk_cfg=None: {"duration_sec": 1.0},
    )

    def _fake_run_backtest(*args, **kwargs):
        run_calls.append({"args": args, "kwargs": dict(kwargs)})
        return fake_result

    monkeypatch.setattr(session_service, "run_prepared_backtest", _fake_run_backtest)

    outcome = session_service.run_backtest_session(
        SessionRequest.from_config(cfg),
        raw_print=lambda *args, **kwargs: None,
        print_summary=False,
        bootstrap=bootstrap,
        summary=_SummaryStub(),
        diagnostics=_DiagnosticsStub(),
    )

    assert outcome.result.payload is fake_result.payload
    assert outcome.strategy is None
    assert clear_calls == [ctx]
    assert len(run_calls) == 1
    assert run_calls[0]["args"][0] is ctx.prepared
    assert ctx.prepared.strategy is None
    assert "trade_func" not in run_calls[0]["kwargs"]
    assert ctx.prepared.spec is None
    assert ctx.prepared.risk_cfg.enable_nv is False


def test_run_backtest_session_writes_jsonl_run_events(monkeypatch, tmp_path) -> None:
    cfg = _make_cfg()
    ctx = _make_ctx(cfg)
    ctx.event_logger = JsonlRunEventLogger(path=tmp_path / "events.jsonl", run_id=ctx.run_id)
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel)
    spec = SimpleNamespace(top_n=3)
    risk_cfg = SimpleNamespace(enabled=False)
    execution_policy = SimpleNamespace(name="policy")
    bootstrap = _BootstrapStub(ctx, strategy, spec, risk_cfg, execution_policy)

    fake_result = curve_result(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]})
    )

    monkeypatch.setattr(
        session_service,
        "write_running_metadata",
        lambda ctx_arg, *, strategy_meta, risk_cfg=None: {"extra": {"status": "running"}},
    )
    monkeypatch.setattr(
        session_service,
        "write_completed_metadata",
        lambda ctx_arg, *, result, strategy_meta=None, risk_cfg=None: {"duration_sec": 1.0},
    )
    monkeypatch.setattr(session_service, "run_prepared_backtest", lambda *args, **kwargs: fake_result)

    outcome = session_service.run_backtest_session(
        SessionRequest.from_config(cfg),
        raw_print=lambda *args, **kwargs: None,
        print_summary=False,
        bootstrap=bootstrap,
        summary=_SummaryStub(),
        diagnostics=_DiagnosticsStub(),
    )

    rows = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    events = [row["event"] for row in rows]
    stages = [row.get("stage") for row in rows if row["event"] == "stage_end"]
    assert outcome.result.payload is fake_result.payload
    assert events[0] == "run_start"
    assert "run_complete" in events
    assert "run_backtest" in stages


def test_run_backtest_session_prints_error_when_engine_fails(monkeypatch) -> None:
    cfg = _make_cfg()
    printed: list[str] = []
    ctx = _make_ctx(cfg)
    ctx.raw_print = lambda *args, **kwargs: printed.append(" ".join(str(arg) for arg in args))
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel)
    spec = SimpleNamespace(top_n=3)
    risk_cfg = SimpleNamespace(enabled=False)
    execution_policy = SimpleNamespace(name="policy")
    bootstrap = _BootstrapStub(ctx, strategy, spec, risk_cfg, execution_policy)

    monkeypatch.setattr(
        session_service,
        "write_running_metadata",
        lambda ctx_arg, *, strategy_meta, risk_cfg=None: {"extra": {"status": "running"}},
    )
    monkeypatch.setattr(
        session_service,
        "write_failed_metadata",
        lambda ctx_arg, *, reason, strategy_meta=None, risk_cfg=None, status="failed": {
            "extra": {"status": status, "reason": reason}
        },
    )
    monkeypatch.setattr(
        session_service,
        "run_prepared_backtest",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("database offline")),
    )

    with pytest.raises(RuntimeError, match="database offline"):
        session_service.run_backtest_session(
            SessionRequest.from_config(cfg),
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
            bootstrap=bootstrap,
            summary=_SummaryStub(),
            diagnostics=_DiagnosticsStub(),
        )

    assert printed[0] == "[ERROR] 回测失败 [run_backtest]: RuntimeError: database offline"
    assert printed[1] == f"详情见日志: {ctx.tag_log_path}"


def test_run_backtest_session_uses_v1_orchestrator_directly(monkeypatch) -> None:
    cfg = _make_cfg()
    ctx = _make_ctx(cfg)
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel)
    spec = SimpleNamespace(top_n=3)
    risk_cfg = SimpleNamespace(enabled=False)
    execution_policy = SimpleNamespace(name="policy")
    bootstrap = _BootstrapStub(ctx, strategy, spec, risk_cfg, execution_policy)
    fake_result = curve_result(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]})
    )
    calls: list[dict[str, object]] = []

    monkeypatch.setattr(
        session_service,
        "write_running_metadata",
        lambda ctx_arg, *, strategy_meta, risk_cfg=None: {"extra": {"status": "running"}},
    )
    monkeypatch.setattr(
        session_service,
        "write_completed_metadata",
        lambda ctx_arg, *, result, strategy_meta=None, risk_cfg=None: {"duration_sec": 1.0},
    )

    def _fake_run_backtest(*args, **kwargs):
        calls.append({"args": args, "kwargs": dict(kwargs)})
        return fake_result

    monkeypatch.setattr(session_service, "run_prepared_backtest", _fake_run_backtest)

    outcome = session_service.run_backtest_session(
        SessionRequest.from_config(cfg),
        raw_print=lambda *args, **kwargs: None,
        print_summary=False,
        bootstrap=bootstrap,
        summary=_SummaryStub(),
        diagnostics=_DiagnosticsStub(),
    )

    assert outcome.result.payload is fake_result.payload
    assert len(calls) == 1
    prepared = calls[0]["args"][0]
    assert prepared is ctx.prepared
    assert (prepared.start_time, prepared.end_time) == ("20240101", "20240131")
    assert prepared.strategy_descriptor is ctx.strategy_descriptor
    assert "trade_func" not in calls[0]["kwargs"]
    assert prepared.cfg is outcome.ctx.runtime_request.config
    assert prepared.cfg == cfg
    assert prepared.spec is spec
    assert prepared.execution_policy is execution_policy
    assert prepared.risk_cfg is risk_cfg
    assert prepared.strategy is strategy
    assert calls[0]["kwargs"]["control"] is ctx.control


def test_run_backtest_session_binds_runtime_stock_code_universe(monkeypatch) -> None:
    cfg = _make_cfg()
    ctx = _make_ctx(cfg)
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel)
    spec = SimpleNamespace(top_n=3, universe_assumption={"type": "runtime_symbols"})
    risk_cfg = SimpleNamespace(enabled=False)
    execution_policy = SimpleNamespace(name="policy")
    bootstrap = _BootstrapStub(ctx, strategy, spec, risk_cfg, execution_policy)
    fake_result = curve_result(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]})
    )
    calls: list[dict[str, object]] = []

    monkeypatch.setattr(
        session_service,
        "write_running_metadata",
        lambda ctx_arg, *, strategy_meta, risk_cfg=None: {"extra": {"status": "running"}},
    )
    monkeypatch.setattr(
        session_service,
        "write_completed_metadata",
        lambda ctx_arg, *, result, strategy_meta=None, risk_cfg=None: {"duration_sec": 1.0},
    )

    def _fake_run_backtest(*args, **kwargs):
        calls.append({"args": args, "kwargs": dict(kwargs)})
        return fake_result

    monkeypatch.setattr(session_service, "run_prepared_backtest", _fake_run_backtest)

    session_service.run_backtest_session(
        SessionRequest.from_config(cfg, stock_code_list=(" aaa.sz ", "BBB.SZ")),
        raw_print=lambda *args, **kwargs: None,
        print_summary=False,
        bootstrap=bootstrap,
        summary=_SummaryStub(),
        diagnostics=_DiagnosticsStub(),
    )

    assert ctx.universe_resolution.source == "runtime.stock_code_list"
    assert ctx.universe_resolution.stock_code_list == ("AAA.SZ", "BBB.SZ")
    assert calls[0]["args"][0].stock_code_list == ("AAA.SZ", "BBB.SZ")
    assert calls[0]["args"][0].universe_resolution is ctx.universe_resolution


def test_run_backtest_session_emits_terminal_progress_for_long_runs(monkeypatch) -> None:
    cfg = _make_cfg()
    cfg.run.quiet = False
    printed: list[str] = []
    ctx = _make_ctx(cfg)
    ctx.raw_print = lambda *args, **kwargs: printed.append(" ".join(str(arg) for arg in args))
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel)
    spec = SimpleNamespace(top_n=3, universe_assumption={"type": "runtime_symbols"})
    bootstrap = _BootstrapStub(
        ctx,
        strategy=strategy,
        spec=spec,
        risk_cfg=SimpleNamespace(enabled=False),
        execution_policy=SimpleNamespace(name="policy"),
    )
    fake_result = curve_result(equity_curve=pd.DataFrame())

    monkeypatch.setattr(
        session_service,
        "write_running_metadata",
        lambda ctx_arg, *, strategy_meta, risk_cfg=None: {"extra": {"status": "running"}},
    )
    monkeypatch.setattr(session_service, "write_completed_metadata", lambda *args, **kwargs: {"duration_sec": 1.0})
    monkeypatch.setattr(session_service, "run_prepared_backtest", lambda *args, **kwargs: fake_result)

    outcome = session_service.run_backtest_session(
        SessionRequest.from_config(cfg, stock_code_list=("aaa.sz", "BBB.SZ")),
        raw_print=lambda *args, **kwargs: None,
        print_summary=False,
        bootstrap=bootstrap,
        summary=_SummaryStub(),
        diagnostics=_DiagnosticsStub(),
    )

    assert outcome.result.payload is fake_result.payload
    assert printed == [
        "[RUN] 正在解析回测股票池...",
        "[RUN] 股票池解析完成: stocks=2",
        "[RUN] 正在执行回测...",
        "[RUN] 回测计算完成，正在整理结果...",
    ]


def test_run_backtest_session_marks_universe_resolution_failure(monkeypatch) -> None:
    cfg = _make_cfg()
    printed: list[str] = []
    ctx = _make_ctx(cfg)
    ctx.raw_print = lambda *args, **kwargs: printed.append(" ".join(str(arg) for arg in args))
    strategy = SimpleNamespace(build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel)
    spec = SimpleNamespace(top_n=3)
    bootstrap = _BootstrapStub(
        ctx,
        strategy=strategy,
        spec=spec,
        risk_cfg=SimpleNamespace(enabled=False),
        execution_policy=SimpleNamespace(name="policy"),
    )

    monkeypatch.setattr(
        session_service,
        "write_running_metadata",
        lambda ctx_arg, *, strategy_meta, risk_cfg=None: {"extra": {"status": "running"}},
    )
    monkeypatch.setattr(
        session_service,
        "write_failed_metadata",
        lambda ctx_arg, *, reason, strategy_meta=None, risk_cfg=None, status="failed": {
            "extra": {"status": status, "reason": reason}
        },
    )

    def _raise_universe_failure(*args, **kwargs):
        _ = args, kwargs
        raise RuntimeError("stock source unavailable")

    monkeypatch.setattr("app.pit_session.bind_runtime_universe", _raise_universe_failure)

    with pytest.raises(RuntimeError, match="stock source unavailable"):
        session_service.run_backtest_session(
            SessionRequest.from_config(cfg),
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
            bootstrap=bootstrap,
            summary=_SummaryStub(),
            diagnostics=_DiagnosticsStub(),
        )

    assert ctx.meta == {
        "extra": {"status": "failed", "reason": "universe_resolution: RuntimeError: stock source unavailable"}
    }
    assert printed == [
        "[ERROR] 回测失败 [universe_resolution]: RuntimeError: stock source unavailable",
        f"详情见日志: {ctx.tag_log_path}",
    ]
