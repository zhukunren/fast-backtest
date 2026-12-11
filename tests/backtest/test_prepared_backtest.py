from __future__ import annotations

import logging
from dataclasses import FrozenInstanceError, replace
from types import MappingProxyType, SimpleNamespace

import pytest

from app import backtest_session_service as session_service
from app.offline_smoke_service import (
    build_offline_smoke_panel,
    materialize_offline_smoke_data,
    offline_smoke_environment,
)
from app.runtime import RunPreparation, RuntimeContext
from app.runtime_host import CancellationToken, ResourceBudgetError, RuntimeCancelledError, RuntimeHost
from app.runtime_request import ResourceRequest, SessionRequest
from backtest.context import RunControl, create_prepared_context, prepare_backtest
from backtest.engines.registry import ENGINE_REGISTRY
from backtest.orchestration import run_prepared_backtest
from config import apply_config_overrides, get_config
from core.constants import COL_UNIVERSE_ELIGIBLE
from core.contracts.execution import get_execution_policy
from core.exceptions import DataValidationError
from core.panel.storage import PricePanel
from strategies.api import load_strategy_descriptor
from strategies.protocol import StrategyPlan
from tests.support.backtest_execution import compute_test_backtest
from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("mode", ["curve", "single"])
def test_after_close_sells_validate_the_execution_symbols(mode):
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "run.run_mode": mode,
            "run.signal_available_at": "after_close",
            "run.exec_sell_timing": "signal_close",
            "run.exec_buy_timing": "next_open",
            "run.exec_allow_after_hours_fixed_price_sell": True,
            "backtest.universe_prefixes": ("300", "301", "688"),
            "backtest.default_stock_code": "000001.SZ",
        },
    )
    with pytest.raises(DataValidationError, match="after-close signal_close sells require stocks in boards"):
        prepare_backtest(cfg=cfg, spec=None, execution_policy=get_execution_policy(cfg), stock_code_list=("000001.SZ",))


def _config(tmp_path, *, mode="curve"):
    return SimpleNamespace(
        run=SimpleNamespace(run_mode=mode, quiet=True),
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        strategy=SimpleNamespace(module="tests.prepared_backtest"),
        paths=SimpleNamespace(signal_data=tmp_path / "signal_data"),
    )


def _context(tmp_path):
    return RuntimeContext(
        _inputs=RunPreparation(cfg=_config(tmp_path), execution_policy=SimpleNamespace(name="policy")),
        start_ts=0.0,
        run_id="preparation-test",
        output_root=tmp_path,
        run_meta_dir=tmp_path / "run_meta",
        tag_log_path=tmp_path / "run.log",
        logger=logging.getLogger("test_prepared_backtest"),
        raw_print=lambda *args: None,
        warn_collector=SimpleNamespace(emit_summary=lambda *args: None),
    )


def test_application_and_calculation_share_one_sealed_preparation(tmp_path):
    app_context = _context(tmp_path)
    pending = app_context.preparation
    spec, risk, universe, requirements = (object() for _ in range(4))
    pending.spec = spec
    pending.risk_cfg = risk
    pending.universe_resolution = universe
    pending.requirements = requirements
    pending.stock_code_list = ("BBB.SZ", "AAA.SZ")
    prepared = app_context.finish_preparation()
    calculation = create_prepared_context(prepared)

    assert app_context.prepared is calculation.prepared is prepared
    assert calculation.cfg is app_context.cfg is prepared.cfg
    assert calculation.spec is app_context.strategy_spec is spec
    assert calculation.risk_cfg is app_context.risk_cfg is risk
    assert calculation.universe_resolution is app_context.universe_resolution is universe
    assert app_context.strategy_runtime_requirements is prepared.requirements is requirements
    assert calculation.stock_code_list == ("BBB.SZ", "AAA.SZ")
    # A retained preparation builder can no longer change the executing run.
    pending.spec = object()
    pending.stock_code_list = ()
    assert calculation.spec is spec
    assert calculation.stock_code_list == ("BBB.SZ", "AAA.SZ")
    with pytest.raises(FrozenInstanceError):
        prepared.spec = None
    with pytest.raises(AttributeError):
        app_context.strategy_spec = None
    with pytest.raises(RuntimeError, match="already complete"):
        app_context.preparation
    with pytest.raises(RuntimeError, match="already complete"):
        app_context.finish_preparation()


def test_every_execution_gets_its_own_account_and_temporal_state(tmp_path):
    prepared = _context(tmp_path).finish_preparation()
    first = create_prepared_context(prepared)
    second = create_prepared_context(prepared)
    assert first.prepared is second.prepared is prepared
    for name in (
        "timing_cache",
        "board_member_cache",
        "board_time_cache",
        "trade_state_runtime",
        "trade_calendar_cache",
        "net_value_runtime",
    ):
        assert getattr(first, name) is not getattr(second, name), name
    first.trade_state_runtime.get_stats_obj().shift_total = 7
    assert second.trade_state_runtime.get_t1_stats(clear=False)["shift"] == 0


@pytest.mark.parametrize("value", [20240101, True])
@pytest.mark.parametrize("bound", ["start_time", "end_time"])
def test_preparation_does_not_turn_numeric_window_bounds_into_valid_date_strings(tmp_path, value, bound):
    with pytest.raises(DataValidationError, match="numeric"):
        prepare_backtest(
            cfg=_config(tmp_path), spec=None, execution_policy=SimpleNamespace(name="policy"), **{bound: value}
        )


def test_preparation_rejects_a_reversed_window(tmp_path):
    with pytest.raises(DataValidationError, match="start_time <= end_time"):
        prepare_backtest(
            cfg=_config(tmp_path),
            spec=None,
            execution_policy=SimpleNamespace(name="policy"),
            start_time="20240201",
            end_time="20240101",
        )


class _AuthorHooks:
    def compute_features(self, panel):
        pytest.fail("preparation executed a feature hook")

    def compute_signals(self, panel):
        pytest.fail("preparation executed a signal hook")

    def build_single_signals(self, frame):
        pytest.fail("preparation executed a single-stock hook")


@pytest.mark.parametrize("mode", ["curve", "single"])
def test_strategy_plan_is_compiled_once_before_runtime_state_is_created(tmp_path, monkeypatch, mode):
    strategy = _AuthorHooks()
    descriptor = SimpleNamespace(strategy=strategy)
    original = StrategyPlan.compile
    calls = []

    def compile_plan(**kwargs):
        calls.append(kwargs["execution_mode"])
        return original(**kwargs)

    monkeypatch.setattr(StrategyPlan, "compile", staticmethod(compile_plan))
    descriptor.plan = StrategyPlan.compile(
        module_path="test.prepared", strategy=strategy, execution_mode="single" if mode == "single" else "panel"
    )
    prepared = prepare_backtest(
        cfg=_config(tmp_path, mode=mode),
        spec=SimpleNamespace(feature_scope="stock"),
        execution_policy=SimpleNamespace(name="policy"),
        strategy=strategy,
        strategy_descriptor=descriptor,
    )
    first = create_prepared_context(prepared)
    second = create_prepared_context(prepared)
    assert calls == (["single"] if mode == "single" else ["panel"])
    assert first.strategy_plan is second.strategy_plan is prepared.strategy_plan
    assert first.strategy is second.strategy is strategy


def test_preparation_rejects_missing_plan_without_compiling(tmp_path, monkeypatch):
    strategy = _AuthorHooks()
    monkeypatch.setattr(StrategyPlan, "compile", lambda **kwargs: pytest.fail("runtime compiled a missing plan"))
    with pytest.raises(DataValidationError, match="loaded descriptor-owned"):
        prepare_backtest(
            cfg=_config(tmp_path),
            spec=None,
            execution_policy=SimpleNamespace(name="policy"),
            strategy=strategy,
            strategy_descriptor=SimpleNamespace(strategy=strategy),
        )


def test_run_control_uses_live_cancellation_and_the_original_commit_boundary(tmp_path):
    prepared = _context(tmp_path).finish_preparation()
    cancellation = CancellationToken()
    control = RunControl(cancellation.raise_if_cancelled, cancellation.begin_completion)
    context = create_prepared_context(prepared, control=control)
    context.check_cancelled()
    assert cancellation.cancel()
    with pytest.raises(RuntimeCancelledError):
        context.check_cancelled()
    with pytest.raises(RuntimeCancelledError):
        context.control.begin_completion()

    completion = CancellationToken()
    context = create_prepared_context(
        prepared, control=RunControl(completion.raise_if_cancelled, completion.begin_completion)
    )
    context.control.begin_completion()
    assert completion.cancel() is False


def test_resource_rejection_occurs_before_application_preparation(tmp_path):
    host = RuntimeHost(memory_budget_bytes=1)
    bootstrap = SimpleNamespace(build_runtime=lambda *args, **kwargs: pytest.fail("preparation ran before admission"))
    try:
        with pytest.raises(ResourceBudgetError):
            session_service.run_backtest_session(
                SessionRequest.from_config(_config(tmp_path), resource_request=ResourceRequest(memory_bytes=2)),
                print_summary=False,
                runtime_host=host,
                bootstrap=bootstrap,
            )
        assert host.budget.stats()["used_memory_bytes"] == 0
    finally:
        host.close()


@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_invalid_context_binding_closes_its_new_logger_and_preserves_the_error(tmp_path, monkeypatch, cleanup_fails):
    request = SessionRequest.from_config(_config(tmp_path))
    context = _context(tmp_path)
    closed = []

    def close(logger):
        closed.append(logger)
        if cleanup_fails:
            raise RuntimeError("cleanup failed")

    monkeypatch.setattr(session_service, "close_run_logger", close)
    with pytest.raises(ValueError, match="runtime request config") as raised:
        session_service._build_session_context(
            request,
            raw_print=print,
            bootstrap=SimpleNamespace(build_runtime=lambda *args, **kwargs: context),
            resources=SimpleNamespace(request=request.runtime),
        )
    assert closed == [context.logger]
    assert context.runtime_resources is None
    if cleanup_fails:
        assert any("cleanup failed" in note for note in raised.value.__notes__)


def test_reused_context_is_rejected_without_closing_its_owner_logger(tmp_path, monkeypatch):
    first = SessionRequest.from_config(_config(tmp_path))
    context = _context(tmp_path)
    context.preparation.cfg = first.config
    original_resources = SimpleNamespace(request=first.runtime, execution_cache=None)
    context.bind_resources(original_resources)
    prepared = context.finish_preparation()
    second = SessionRequest.from_config(_config(tmp_path))
    monkeypatch.setattr(session_service, "close_run_logger", lambda logger: pytest.fail("closed another run's logger"))
    with pytest.raises(ValueError, match="fresh preparation context"):
        session_service._build_session_context(
            second,
            raw_print=print,
            bootstrap=SimpleNamespace(build_runtime=lambda *args, **kwargs: context),
            resources=SimpleNamespace(request=second.runtime),
        )
    assert context.runtime_resources is original_resources
    assert context.prepared is prepared


def test_invalid_control_binding_does_not_claim_runtime_resources(tmp_path):
    request = SessionRequest.from_config(_config(tmp_path))
    context = _context(tmp_path)
    context.preparation.cfg = request.config
    original_control = context.control
    with pytest.raises(TypeError, match="callbacks"):
        context.bind_resources(SimpleNamespace(request=request.runtime, check_cancelled=0))
    assert context.runtime_resources is None
    assert context.control is original_control


@pytest.fixture
def offline_inputs(tmp_path):
    sample = tmp_path / "data"
    materialize_offline_smoke_data(sample)
    panel = sample / "panel.parquet"
    build_offline_smoke_panel(sample, panel)
    with offline_smoke_environment(sample, panel_path=panel, output_root=tmp_path / "run"):
        yield apply_config_overrides(
            get_config(reload=True),
            {
                "panel.daily_fields": (),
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


PORTFOLIO_MODE_CASES = (
    ("broker", "curve"),
    ("broker", "assess"),
    ("fixed_rebalance", "curve"),
    ("legacy", "curve"),
    ("legacy", "assess"),
    ("slot", "curve"),
    ("slot", "assess"),
    ("slot_broker", "curve"),
    ("slot_broker", "assess"),
    ("target_weight", "curve"),
    ("target_weight", "assess"),
)


def _portfolio_inputs(offline_inputs, engine, mode):
    overrides = {"portfolio.engine": engine, "run.run_mode": mode}
    if engine == "target_weight":
        overrides["strategy.module"] = "strategy_library.builtin.target_weight_smoke"
    cfg = apply_config_overrides(offline_inputs, overrides)
    descriptor = load_strategy_descriptor(cfg.strategy.module)
    return {
        "cfg": cfg,
        "spec": None if engine == "fixed_rebalance" else descriptor.spec,
        "execution_policy": get_execution_policy(cfg),
        "risk_cfg": descriptor.risk_control,
        "strategy": None if engine == "fixed_rebalance" else descriptor.strategy,
        "strategy_descriptor": None if engine == "fixed_rebalance" else descriptor,
    }


def test_prepared_regressions_cover_every_registered_engine_mode():
    registered_modes = {
        (engine, mode) for engine, registration in ENGINE_REGISTRY.items() for mode in registration.definition.profiles
    }
    assert set(PORTFOLIO_MODE_CASES) == registered_modes


@pytest.mark.integration
@pytest.mark.parametrize(("engine", "mode"), PORTFOLIO_MODE_CASES)
def test_prepared_execution_matches_the_direct_adapter_and_repeated_runs(offline_inputs, engine, mode):
    inputs = _portfolio_inputs(offline_inputs, engine, mode)
    cfg = inputs["cfg"]
    direct = compute_test_backtest(cfg.backtest.start_time, cfg.backtest.end_time, run_id="prepared-parity", **inputs)
    prepared = prepare_backtest(**inputs)
    first = run_prepared_backtest(prepared, run_id="prepared-parity")
    second = run_prepared_backtest(prepared, run_id="prepared-parity")
    expected = financial_digest_from_result(direct)
    assert financial_digest_from_result(first) == expected
    assert financial_digest_from_result(second) == expected


@pytest.mark.integration
@pytest.mark.parametrize(("engine", "mode"), PORTFOLIO_MODE_CASES)
def test_engine_entry_rejects_lost_buy_eligibility(offline_inputs, engine, mode, monkeypatch):
    cfg = apply_config_overrides(offline_inputs, {"backtest.exclude_st": True})
    prepared = prepare_backtest(**_portfolio_inputs(cfg, engine, mode))
    needs_eligibility = engine != "fixed_rebalance"
    assert prepared.require_buy_eligibility is needs_eligibility
    original = PricePanel.quote_store

    def without_eligibility(panel, columns=None):
        quotes = original(panel, columns)
        if needs_eligibility:
            assert panel.universe_eligible is not None
            assert COL_UNIVERSE_ELIGIBLE in quotes.columns
        filtered = {name: values for name, values in quotes.columns.items() if name != COL_UNIVERSE_ELIGIBLE}
        return replace(quotes, columns=MappingProxyType(filtered))

    monkeypatch.setattr(PricePanel, "quote_store", without_eligibility)
    if needs_eligibility:
        with pytest.raises(DataValidationError, match=f"engine QuoteStore .*{COL_UNIVERSE_ELIGIBLE}"):
            run_prepared_backtest(prepared)
    else:
        result = run_prepared_backtest(prepared)
        assert result.payload.execution is not None


def test_pit_stock_pool_requires_buy_eligibility_with_st_filter_disabled(offline_inputs):
    cfg = apply_config_overrides(offline_inputs, {"backtest.exclude_st": False})
    inputs = _portfolio_inputs(cfg, "legacy", "curve")
    assert prepare_backtest(**inputs).require_buy_eligibility is False
    assert prepare_backtest(**inputs, pit_snapshot=SimpleNamespace()).require_buy_eligibility is True


@pytest.mark.integration
@pytest.mark.parametrize("interruption", ["cancel", "failure"])
def test_preparation_interruption_preserves_lifecycle_and_next_run(offline_inputs, monkeypatch, interruption):
    cfg = apply_config_overrides(offline_inputs, {"run.run_mode": "curve", "portfolio.engine": "legacy"})
    host = RuntimeHost(memory_budget_bytes=64 * 1024**2)
    fresh = RuntimeHost(memory_budget_bytes=64 * 1024**2)
    original_prepare = RuntimeContext.finish_preparation
    captured = []

    def finish_and_interrupt(ctx):
        prepared = original_prepare(ctx)
        captured.append(ctx)
        if interruption == "cancel":
            assert host.cancel(ctx.run_id)
        return prepared

    def execution(*args, **kwargs):
        if interruption == "cancel":
            pytest.fail("cancelled preparation reached execution")
        raise ValueError("execution failed after preparation")

    try:
        with monkeypatch.context() as patch:
            patch.setattr(RuntimeContext, "finish_preparation", finish_and_interrupt)
            patch.setattr(session_service, "run_prepared_backtest", execution)
            expected_error = RuntimeCancelledError if interruption == "cancel" else ValueError
            with pytest.raises(expected_error):
                session_service.run_backtest_session(
                    SessionRequest.from_config(cfg),
                    runtime_host=host,
                    print_summary=False,
                    raw_print=lambda *args: None,
                )
        failed = captured[0]
        assert failed.prepared is not None
        assert failed.meta["extra"]["status"] == ("cancelled" if interruption == "cancel" else "failed")
        assert host.stats()["cancelled" if interruption == "cancel" else "failed"] == 1
        assert host.budget.stats()["used_memory_bytes"] == 0
        replay = session_service.run_backtest_session(
            SessionRequest.from_config(cfg), runtime_host=host, print_summary=False, raw_print=lambda *args: None
        )
        reference = session_service.run_backtest_session(
            SessionRequest.from_config(cfg), runtime_host=fresh, print_summary=False, raw_print=lambda *args: None
        )
        assert replay.ctx.prepared is not failed.prepared
        assert financial_digest_from_result(replay.result) == financial_digest_from_result(reference.result)
    finally:
        host.close()
        fresh.close()
