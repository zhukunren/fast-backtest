from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from app.backtest_session_service import run_backtest_session
from app.offline_smoke_service import (
    build_offline_smoke_panel,
    materialize_offline_smoke_data,
    offline_smoke_environment,
)
from app.runtime_host import CancellationToken, RuntimeCancelledError, RuntimeHost
from app.runtime_request import RuntimeRequest, SessionRequest
from backtest.artifacts import ArtifactPolicy, current_pointer_path, has_pending_generation
from backtest.execution_state_machine import ExecutionPhase, ExecutionStateMachine
from config import apply_config_overrides, get_config
from core.contracts.execution import get_execution_policy
from core.runtime.events import default_run_events_path, read_run_event_entries, summarize_run_events
from strategies.api import load_strategy_descriptor
from tests.support.backtest_execution import compute_test_backtest
from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result


@pytest.fixture
def cancellation_runtime(tmp_path):
    sample = tmp_path / "fixture"
    materialize_offline_smoke_data(sample)
    panel = sample / "panel.parquet"
    build_offline_smoke_panel(sample, panel)
    with offline_smoke_environment(sample, profile_timing=False, panel_path=panel, output_root=tmp_path / "run"):
        cfg = apply_config_overrides(
            get_config(reload=True),
            {
                "panel.daily_fields": (),
                "run.run_mode": "curve",
                "run.signal_available_at": "after_close",
                "run.exec_buy_timing": "next_open",
                "run.exec_sell_timing": "next_open",
                "run.exec_shift_t1": True,
                "run.exec_allow_intraday": False,
                "run.exec_allow_after_hours_fixed_price_sell": False,
                "fixed_rebalance.target_weights": '{"300001.SZ": 1.0}',
                "trade_constraints.enable_volume_limit": False,
            },
        )
        host = RuntimeHost(memory_budget_bytes=64 * 1024**2)
        try:
            yield cfg, host
        finally:
            host.close()
        assert host.budget.stats()["used_memory_bytes"] == 0


@pytest.mark.parametrize("cancel_phase", ["open", "close"])
def test_state_machine_stops_at_phase_boundaries_including_the_last_phase(cancel_phase):
    token = CancellationToken()
    calls = []

    def phase(name):
        def execute(day, day_np):
            calls.append(name)
            if name == cancel_phase:
                token.cancel()

        return ExecutionPhase(name, execute)

    machine = ExecutionStateMachine(
        trade_days=["2025-01-02"], phases=(phase("open"), phase("close")), check_cancelled=token.raise_if_cancelled
    )
    with pytest.raises(RuntimeCancelledError):
        machine.run()
    assert calls == (["open"] if cancel_phase == "open" else ["open", "close"])


def test_cancelled_token_cannot_enter_completion():
    token = CancellationToken()
    assert token.cancel() is True
    with pytest.raises(RuntimeCancelledError):
        token.begin_completion()


def test_cancel_and_completion_have_one_atomic_winner():
    for _ in range(20):
        token = CancellationToken()
        ready = threading.Barrier(2)

        def cancel():
            ready.wait(timeout=3)
            return token.cancel()

        def complete():
            ready.wait(timeout=3)
            try:
                token.begin_completion()
            except RuntimeCancelledError:
                return False
            return True

        with ThreadPoolExecutor(max_workers=2) as executor:
            cancelled = executor.submit(cancel)
            completed = executor.submit(complete)
            assert cancelled.result(timeout=3) != completed.result(timeout=3)


@pytest.mark.parametrize("completing", [False, True])
def test_execution_error_is_preserved_and_counted_as_failure_even_when_cancel_is_requested(tmp_path, completing):
    host = RuntimeHost(memory_budget_bytes=64)
    error = ValueError("account execution failed")

    def fail(resources):
        if completing:
            resources.begin_completion()
        assert host.cancel(resources.request.run_id) is (not completing)
        raise error

    try:
        with pytest.raises(ValueError) as raised:
            host.run(RuntimeRequest(output_root=tmp_path), runner=fail)
        assert raised.value is error
        assert host.stats()["failed"] == 1
        assert host.stats()["cancelled"] == 0
    finally:
        host.close()


@pytest.mark.parametrize("stop", ["cancel", "close"])
def test_host_completion_rejects_late_cancellation_without_reversing_success(tmp_path, stop):
    host = RuntimeHost(memory_budget_bytes=64)

    def complete(resources):
        resources.begin_completion()
        if stop == "cancel":
            assert host.cancel(resources.request.run_id) is False
        else:
            host.close()
        return "committed"

    try:
        assert host.run(RuntimeRequest(output_root=tmp_path), runner=complete) == "committed"
        assert host.stats()["completed"] == 1
        assert host.stats()["cancelled"] == 0
    finally:
        host.close()


def _cancellation_owner(engine):
    if engine in {"legacy", "slot", "slot_broker"}:
        from backtest.allocation.transition import AllocationTransitionOwner

        return AllocationTransitionOwner, "process_trade_day"
    if engine == "broker":
        from backtest.broker import runner

        return runner, "_run_broker_day"
    if engine == "fixed_rebalance":
        from backtest.allocation import static as static_allocation

        return static_allocation, "_build_daily_row"
    from backtest.target_weight.runner import TargetWeightRunner

    return TargetWeightRunner, "_snapshot"


def _execute_reference(cfg, descriptor, resources):
    return compute_test_backtest(
        cfg.backtest.start_time,
        cfg.backtest.end_time,
        cfg=cfg,
        spec=descriptor.spec,
        strategy=descriptor.strategy,
        strategy_descriptor=descriptor,
        execution_policy=get_execution_policy(cfg),
        risk_cfg=descriptor.risk_control,
        runtime_resources=resources,
    )


@pytest.mark.parametrize("stage", ["compute_features", "apply_cross_section_stage", "execute_signal_stage"])
def test_cancellation_between_signal_stages_prevents_the_next_stage(cancellation_runtime, monkeypatch, stage):
    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    cfg, host = cancellation_runtime
    descriptor = load_strategy_descriptor(cfg.strategy.module)
    request = RuntimeRequest.for_session(cfg)
    original = getattr(DecisionProgramExecutor, stage)

    def cancel_after_stage(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        assert host.cancel(request.run_id)
        return result

    def unexpected_next_stage(*args, **kwargs):
        pytest.fail("cancelled request entered the next signal stage")

    monkeypatch.setattr(DecisionProgramExecutor, stage, cancel_after_stage)
    if stage == "compute_features":
        monkeypatch.setattr(DecisionProgramExecutor, "apply_cross_section_stage", unexpected_next_stage)
    elif stage == "apply_cross_section_stage":
        monkeypatch.setattr(type(descriptor.plan), "execute_signals", unexpected_next_stage)
    else:
        monkeypatch.setattr("backtest.orchestration.signal_pipeline.build_selection", unexpected_next_stage)
    with pytest.raises(RuntimeCancelledError):
        host.run(request, runner=lambda resources: _execute_reference(cfg, descriptor, resources))


def test_cancellation_after_slot_accounting_prevents_ledger_projection(cancellation_runtime, monkeypatch):
    from backtest.netvalue import merge

    cfg, host = cancellation_runtime
    cfg = apply_config_overrides(cfg, {"portfolio.engine": "slot_broker"})
    descriptor = load_strategy_descriptor(cfg.strategy.module)
    request = RuntimeRequest.for_session(cfg)
    original = merge.build_position_and_returns_cash_result
    calls = []

    def cancel_after_accounting(*args, **kwargs):
        result = original(*args, **kwargs)
        calls.append("accounting")
        assert host.cancel(request.run_id)
        return result

    monkeypatch.setattr(merge, "build_position_and_returns_cash_result", cancel_after_accounting)
    monkeypatch.setattr(
        merge._artifacts, "build_slot_broker_artifacts", lambda **kwargs: pytest.fail("cancelled ledger was projected")
    )
    with pytest.raises(RuntimeCancelledError):
        host.run(request, runner=lambda resources: _execute_reference(cfg, descriptor, resources))
    assert calls == ["accounting"]


@pytest.mark.parametrize(
    ("engine", "mode"),
    [
        (engine, mode)
        for engine in ("legacy", "slot", "slot_broker", "broker", "target_weight")
        for mode in ("curve", "assess")
    ]
    + [("fixed_rebalance", "curve")],
)
def test_each_engine_stops_mid_execution_and_next_request_has_a_fresh_account(
    cancellation_runtime, monkeypatch, engine, mode
):
    cfg, host = cancellation_runtime
    module = (
        "strategy_library.builtin.target_weight_smoke"
        if engine == "target_weight"
        else "strategy_library.builtin.offline_smoke"
    )
    cfg = apply_config_overrides(cfg, {"portfolio.engine": engine, "run.run_mode": mode, "strategy.module": module})
    descriptor = load_strategy_descriptor(module)
    request = RuntimeRequest.for_session(cfg)

    def execute(resources):
        fixed = engine == "fixed_rebalance"
        return compute_test_backtest(
            cfg.backtest.start_time,
            cfg.backtest.end_time,
            cfg=cfg,
            spec=None if fixed else descriptor.spec,
            strategy=None if fixed else descriptor.strategy,
            strategy_descriptor=None if fixed else descriptor,
            execution_policy=get_execution_policy(cfg),
            risk_cfg=descriptor.risk_control,
            runtime_resources=resources,
        )

    owner, name = _cancellation_owner(engine)
    original = getattr(owner, name)
    calls = []

    def cancel_after_first_phase(*args, **kwargs):
        result = original(*args, **kwargs)
        calls.append("phase")
        host.cancel(request.run_id)
        return result

    monkeypatch.setattr(owner, name, cancel_after_first_phase)
    with pytest.raises(RuntimeCancelledError):
        host.run(request, runner=execute)
    assert calls == ["phase"]
    assert host.stats()["cancelled"] == 1
    assert host.stats()["active"] is False
    monkeypatch.setattr(owner, name, original)
    recovered = host.run(replace(request, run_id="recovered"), runner=execute)
    with_host = financial_digest_from_result(recovered)[0]
    fresh = RuntimeHost(memory_budget_bytes=64 * 1024**2)
    try:
        without_history = financial_digest_from_result(fresh.run(replace(request, run_id="fresh"), runner=execute))[0]
    finally:
        fresh.close()
    assert with_host == without_history


def test_session_cancellation_aborts_staged_generation_and_records_cancelled(cancellation_runtime, monkeypatch):
    from app.diagnostics_service import BacktestDiagnosticsService

    cfg, host = cancellation_runtime
    request = RuntimeRequest.for_session(cfg, output_policy=ArtifactPolicy.FULL)
    monkeypatch.setenv("RUN_EVENTS_JSONL", "1")
    run_backtest_session(
        SessionRequest.from_config(cfg, artifact_policy="full"),
        runtime_host=host,
        print_summary=False,
        raw_print=lambda *_: None,
    )
    original_pointer = current_pointer_path(request.output_root).read_bytes()

    def cancel_diagnostics(self, ctx, result, **kwargs):
        assert has_pending_generation(ctx.output_root, ctx.run_id)
        assert host.cancel(ctx.run_id)

    monkeypatch.setattr(BacktestDiagnosticsService, "collect_and_write", cancel_diagnostics)
    with pytest.raises(RuntimeCancelledError):
        run_backtest_session(SessionRequest(request), runtime_host=host, print_summary=False, raw_print=lambda *_: None)
    root = request.output_root
    metadata = json.loads((root / "run_meta" / f"{request.run_id}.json").read_text(encoding="utf-8"))
    assert metadata["extra"]["status"] == "cancelled"
    assert not has_pending_generation(root, request.run_id)
    assert current_pointer_path(root).read_bytes() == original_pointer
    events = read_run_event_entries(default_run_events_path(root / "run_meta", run_id=request.run_id))
    assert summarize_run_events(events)["status"] == "cancelled"
    assert not any(event["event"] == "run_complete" for event in events)


@pytest.mark.parametrize("stop", ["cancel", "close"])
def test_session_completion_is_the_cancellation_boundary(cancellation_runtime, monkeypatch, stop):
    import app.backtest_session_service as service

    cfg, host = cancellation_runtime
    request = RuntimeRequest.for_session(cfg, output_policy=ArtifactPolicy.NONE)
    original = service.write_completed_metadata

    def complete(ctx, **kwargs):
        if stop == "cancel":
            assert host.cancel(ctx.run_id) is False
        else:
            host.close()
        return original(ctx, **kwargs)

    monkeypatch.setattr(service, "write_completed_metadata", complete)
    outcome = run_backtest_session(
        SessionRequest(request), runtime_host=host, print_summary=False, raw_print=lambda *_: None
    )
    assert outcome.ctx.meta["extra"]["status"] == "completed"
    assert host.stats()["completed"] == 1
    assert host.stats()["cancelled"] == 0
