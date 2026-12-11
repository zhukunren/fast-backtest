from __future__ import annotations

import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import app.backtest_session_service as session_service
import app.runtime_bootstrap_service as runtime_bootstrap
import core.logging as core_logging
import core.runtime.metadata as run_metadata
from app.runtime import RunPreparation, RuntimeContext
from app.runtime_request import SessionRequest
from core.logging import close_run_logger, get_run_logger
from tests.support.run_result_factory import curve_result
from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

pytestmark = pytest.mark.unit


def test_create_run_id_is_unique_under_fixed_clock_and_concurrency(monkeypatch) -> None:
    fixed_now = datetime(2026, 7, 25, 13, 14, 15, 123456)
    monkeypatch.setattr(run_metadata, "datetime", SimpleNamespace(now=lambda: fixed_now))

    with ThreadPoolExecutor(max_workers=32) as pool:
        run_ids = list(pool.map(lambda _: run_metadata.create_run_id(), range(1024)))

    prefix = f"20260725_131415_123456_{os.getpid()}_"
    pattern = re.compile(rf"^{re.escape(prefix)}[0-9a-f]{{32}}$")
    assert len(set(run_ids)) == len(run_ids)
    assert all(pattern.fullmatch(run_id) for run_id in run_ids)


def test_close_run_logger_flushes_closes_and_removes_registry_entry(tmp_path: Path) -> None:
    run_id = "20260725_131415_123456_1234_0123456789abcdef"
    logger = get_run_logger(run_id, tmp_path)
    handler = next(item for item in logger.handlers if isinstance(item, logging.FileHandler))
    log_path = tmp_path / f"backtest_{run_id}.log"

    logger.info("lifecycle contract")
    assert logging.Logger.manager.loggerDict.get(logger.name) is logger

    close_run_logger(logger)

    assert handler not in logger.handlers
    assert handler.stream is None
    assert logger.name not in logging.Logger.manager.loggerDict
    assert "INFO lifecycle contract" in log_path.read_text(encoding="utf-8")

    renamed = log_path.with_suffix(".closed.log")
    log_path.rename(renamed)
    close_run_logger(logger)
    assert renamed.is_file()


def test_close_run_logger_preserves_external_handlers(tmp_path: Path) -> None:
    logger = get_run_logger("external-handler", tmp_path)
    external_handler = logging.NullHandler()
    logger.addHandler(external_handler)

    close_run_logger(logger)

    assert logger.handlers == [external_handler]
    assert logging.Logger.manager.loggerDict.get(logger.name) is logger

    logger.removeHandler(external_handler)
    external_handler.close()
    close_run_logger(logger)
    assert logger.name not in logging.Logger.manager.loggerDict


def test_run_logger_concurrent_get_and_close_are_single_owner(tmp_path: Path) -> None:
    run_id = "concurrent-owner"

    with ThreadPoolExecutor(max_workers=16) as pool:
        loggers = list(pool.map(lambda _: get_run_logger(run_id, tmp_path), range(128)))

    logger = loggers[0]
    assert all(item is logger for item in loggers)
    assert len([item for item in logger.handlers if isinstance(item, logging.FileHandler)]) == 1

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(close_run_logger, loggers))

    assert logger.handlers == []
    assert logger.name not in logging.Logger.manager.loggerDict


def test_close_run_logger_safely_suppresses_cleanup_failure(monkeypatch) -> None:
    logger = logging.getLogger("safe-close-contract")
    close_calls: list[object] = []

    def fail_close(value: object) -> None:
        close_calls.append(value)
        raise RuntimeError("close failed")

    monkeypatch.setattr(core_logging, "close_run_logger", fail_close)

    core_logging.close_run_logger_safely(logger)
    core_logging.close_run_logger_safely(None)

    assert close_calls == [logger]


def test_build_runtime_closes_logger_when_later_bootstrap_step_fails(monkeypatch, tmp_path: Path) -> None:
    logger = _LoggerStub()
    close_calls: list[object] = []
    cfg = SimpleNamespace(
        paths=SimpleNamespace(signal_data=tmp_path / "signal_data"), strategy=SimpleNamespace(module="strategy.test")
    )

    monkeypatch.setattr(runtime_bootstrap, "create_run_id", lambda: "bootstrap-failure")
    monkeypatch.setattr(runtime_bootstrap, "get_run_logger", lambda *args, **kwargs: logger)
    monkeypatch.setattr(runtime_bootstrap, "close_run_logger", close_calls.append)
    monkeypatch.setattr(
        runtime_bootstrap,
        "JsonlRunEventLogger",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("event logger failed")),
    )

    with pytest.raises(RuntimeError, match="event logger failed"):
        runtime_bootstrap.RuntimeBootstrapService().build_runtime(
            cfg, raw_print=lambda *args, **kwargs: None, warn_collector=SimpleNamespace()
        )

    assert close_calls == [logger]


class _LoggerStub:
    def info(self, *args, **kwargs) -> None:
        _ = args, kwargs

    def exception(self, *args, **kwargs) -> None:
        _ = args, kwargs


class _SessionBootstrapStub:
    def __init__(self, ctx: SimpleNamespace, *, exit_path: str) -> None:
        self.ctx = ctx
        self.exit_path = exit_path
        self.strategy = SimpleNamespace(
            build_panel_features=lambda panel: panel, build_panel_signals=lambda panel: panel
        )
        self.spec = SimpleNamespace(top_n=1)
        self.risk_cfg = SimpleNamespace(enabled=False)
        self.execution_policy = SimpleNamespace(name="policy")
        self.ctx.preparation.strategy_descriptor = SimpleNamespace(strategy=self.strategy, plan=object())

    def build_runtime(self, cfg, *, raw_print, warn_collector, run_id=None, output_root=None):
        _ = raw_print, warn_collector, run_id, output_root
        self.ctx.preparation.cfg = cfg
        return self.ctx

    def log_execution_policy(self, ctx):
        _ = ctx
        return self.execution_policy

    def validate_and_log_config(self, ctx) -> bool:
        _ = ctx
        return self.exit_path != "validation_failure"

    def log_run_start(self, ctx) -> None:
        _ = ctx

    def load_strategy_or_fail(self, ctx, *, reload_module=True):
        _ = ctx, reload_module
        return None if self.exit_path == "load_failure" else self.strategy

    def clear_outputs_if_needed(self, ctx) -> None:
        _ = ctx

    def log_strategy_contract(self, ctx, strategy):
        _ = ctx, strategy
        return self.spec, self.risk_cfg


class _DiagnosticsStub:
    def collect_and_write(self, ctx, result, *, ensure_meta) -> None:
        _ = ctx, result, ensure_meta


def _session_fixture(exit_path: str) -> tuple[SimpleNamespace, _SessionBootstrapStub]:
    cfg = SimpleNamespace(
        run=SimpleNamespace(quiet=True), backtest=SimpleNamespace(start_time="20240101", end_time="20240131")
    )
    ctx = RuntimeContext(
        _inputs=RunPreparation(cfg=cfg),
        start_ts=0.0,
        run_id=f"session-{exit_path}",
        output_root=None,
        run_meta_dir=Path("output/run_meta"),
        tag_log_path=Path(f"output/logs/session-{exit_path}.log"),
        logger=_LoggerStub(),
        raw_print=lambda *args, **kwargs: None,
        warn_collector=SimpleNamespace(emit_summary=lambda raw_print: None),
        meta=None,
        event_logger=None,
    )
    return cfg, _SessionBootstrapStub(ctx, exit_path=exit_path)


@pytest.mark.parametrize(
    ("exit_path", "raises"),
    [("success", False), ("validation_failure", False), ("load_failure", False), ("execution_failure", True)],
)
def test_run_backtest_session_closes_logger_once_on_every_exit_path(monkeypatch, exit_path: str, raises: bool) -> None:
    cfg, bootstrap = _session_fixture(exit_path)
    fake_result = curve_result(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]})
    )
    close_calls: list[object] = []

    monkeypatch.setattr(session_service, "close_run_logger", close_calls.append)
    monkeypatch.setattr(session_service, "write_running_metadata", lambda *args, **kwargs: {})
    monkeypatch.setattr(session_service, "write_completed_metadata", lambda *args, **kwargs: {"duration_sec": 0.0})
    monkeypatch.setattr(session_service, "write_failed_metadata", lambda *args, **kwargs: {})
    if raises:
        monkeypatch.setattr(
            session_service,
            "run_prepared_backtest",
            lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("execution failed")),
        )
        with pytest.raises(ValueError, match="execution failed"):
            session_service.run_backtest_session(
                SessionRequest.from_config(cfg),
                print_summary=False,
                bootstrap=bootstrap,
                diagnostics=_DiagnosticsStub(),
            )
    else:
        monkeypatch.setattr(session_service, "run_prepared_backtest", lambda *args, **kwargs: fake_result)
        session_service.run_backtest_session(
            SessionRequest.from_config(cfg), print_summary=False, bootstrap=bootstrap, diagnostics=_DiagnosticsStub()
        )

    assert close_calls == [bootstrap.ctx.logger]


def test_logger_cleanup_failure_does_not_mask_execution_error(monkeypatch) -> None:
    cfg, bootstrap = _session_fixture("execution_failure")

    monkeypatch.setattr(session_service, "write_running_metadata", lambda *args, **kwargs: {})
    monkeypatch.setattr(session_service, "write_failed_metadata", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        session_service,
        "run_prepared_backtest",
        lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("original execution error")),
    )
    monkeypatch.setattr(
        session_service, "close_run_logger", lambda logger: (_ for _ in ()).throw(RuntimeError("cleanup error"))
    )

    with pytest.raises(ValueError, match="original execution error"):
        session_service.run_backtest_session(
            SessionRequest.from_config(cfg), print_summary=False, bootstrap=bootstrap, diagnostics=_DiagnosticsStub()
        )


@pytest.mark.parametrize("broken", [None, "logger", "console", "events", "metadata", "summary", "reporter", "all"])
def test_failure_reporting_preserves_the_execution_error_and_attempts_each_channel(monkeypatch, broken) -> None:
    cfg, bootstrap = _session_fixture("execution_failure")
    ctx = bootstrap.ctx
    original = ValueError("original account failure")
    writes: list[str] = []
    events: list[str] = []
    closed: list[object] = []

    def notify(channel: str) -> None:
        if broken in {channel, "all"}:
            raise OSError(f"{channel} unavailable")

    def fail_execution(*args, **kwargs):
        raise original

    def write_failed(ctx, *, reason, **kwargs):
        writes.append(reason)
        notify("metadata")
        return {"extra": {"status": "failed", "reason": reason}}

    def emit(event: str, **kwargs) -> None:
        if event == "run_failed":
            events.append(event)
            notify("events")

    ctx.raw_print = lambda *args: notify("console")
    ctx.logger.exception = lambda *args, **kwargs: notify("logger")
    ctx.warn_collector.emit_summary = lambda raw_print: notify("summary")
    ctx.event_logger = SimpleNamespace(emit=emit, span=lambda *args: nullcontext())
    monkeypatch.setattr(session_service, "write_running_metadata", lambda *args, **kwargs: {})
    monkeypatch.setattr(session_service, "write_failed_metadata", write_failed)
    monkeypatch.setattr(session_service, "run_prepared_backtest", fail_execution)
    monkeypatch.setattr(session_service, "close_run_logger", closed.append)
    if broken == "reporter":
        monkeypatch.setattr(
            session_service, "_record_unhandled_session_failure", lambda *args, **kwargs: notify("reporter")
        )

    with pytest.raises(ValueError) as raised:
        session_service.run_backtest_session(
            SessionRequest.from_config(cfg), print_summary=False, bootstrap=bootstrap, diagnostics=_DiagnosticsStub()
        )
    assert raised.value is original
    assert closed == [ctx.logger]
    assert len(writes) == len(events) == (0 if broken == "reporter" else 1)
    assert all(reason == "run_backtest: ValueError: original account failure" for reason in writes)
    if broken is not None:
        assert original.__notes__


@pytest.mark.parametrize("broken", ["logger", "events"])
def test_notifications_cannot_downgrade_a_completed_session(monkeypatch, broken: str) -> None:
    cfg, bootstrap = _session_fixture("success")
    ctx = bootstrap.ctx
    result = curve_result(equity_curve=pd.DataFrame())
    failures: list[str] = []
    closed: list[object] = []

    def complete(ctx, **kwargs):
        ctx.meta = {"extra": {"status": "completed"}, "duration_sec": 0.0}
        return ctx.meta

    def log_info(message, *args):
        if broken == "logger" and message.startswith("run_complete"):
            raise OSError("logger unavailable")

    def emit(event, **kwargs):
        if broken == "events" and event == "run_complete":
            raise OSError("events unavailable")

    ctx.logger.info = log_info
    ctx.event_logger = SimpleNamespace(emit=emit, span=lambda *args: nullcontext())
    monkeypatch.setattr(session_service, "write_running_metadata", lambda *args, **kwargs: {})
    monkeypatch.setattr(session_service, "write_completed_metadata", complete)
    monkeypatch.setattr(session_service, "write_failed_metadata", lambda *args, **kwargs: failures.append("failed"))
    monkeypatch.setattr(session_service, "run_prepared_backtest", lambda *args, **kwargs: result)
    monkeypatch.setattr(session_service, "close_run_logger", closed.append)

    outcome = session_service.run_backtest_session(
        SessionRequest.from_config(cfg), print_summary=False, bootstrap=bootstrap, diagnostics=_DiagnosticsStub()
    )
    assert financial_digest_from_result(outcome.result) == financial_digest_from_result(result)
    assert ctx.meta["extra"]["status"] == "completed"
    assert failures == []
    assert closed == [ctx.logger]
