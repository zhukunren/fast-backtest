from __future__ import annotations

from collections.abc import Mapping
from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.decisions import DecisionBatch, DecisionIdentity
from backtest.engines import (
    ENGINE_REGISTRY,
    CalculationPolicy,
    EngineRequest,
    EngineRuntimeConfig,
    EngineServices,
    EngineSpec,
    ExecutionProfile,
    RunSpec,
    resolve_execution,
)
from backtest.engines.contracts import CASH_AGGREGATE, CASH_LEDGER, CLOSE_AGGREGATE
from backtest.engines.vectorized import VectorizedPreset
from backtest.orchestration.assessment_projection import project_assessment_summary
from backtest.result import LedgerExecutionArtifacts, VectorizedExecutionArtifacts
from core.exceptions import DataValidationError
from core.execution_policy import get_execution_policy
from strategies.spec import get_strategy_risk_config, get_strategy_spec
from tests_support.panel_native_fixtures import make_panel_selection
from tests_support.slot_broker_engine import DummyStrategy, make_slot_like_cfg, make_trading_df

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("engine", "mode", "model", "calculation", "report"),
    [
        ("legacy", "curve", "close_returns", "aggregate", "curve"),
        ("legacy", "assess", "close_returns", "segments", "signal_assessment"),
        ("slot", "curve", "cash_slots", "aggregate", "curve"),
        ("slot", "assess", "cash_slots", "segments", "signal_assessment"),
        ("slot_broker", "curve", "cash_slots", "ledger", "curve"),
        ("slot_broker", "assess", "cash_slots", "segments", "signal_assessment"),
        ("broker", "curve", "shared_cash", "ledger", "curve"),
        ("broker", "assess", "shared_cash", "ledger", "ledger_assessment"),
        ("fixed_rebalance", "curve", "shared_cash", "rebalance", "curve"),
        ("target_weight", "curve", "shared_cash", "ledger", "curve"),
        ("target_weight", "assess", "shared_cash", "ledger", "ledger_assessment"),
    ],
)
def test_legacy_modes_resolve_to_explicit_financial_and_report_policies(engine, mode, model, calculation, report):
    route = resolve_execution(engine, mode)
    assert (route.calculation.account_model, route.calculation.kind, route.report_kind) == (model, calculation, report)
    assert route.profile is ENGINE_REGISTRY[engine].profiles[mode]
    assert route.data_scope == "universe"
    assert route.run_mode == mode
    assert route.decision_source == ("config" if engine == "fixed_rebalance" else "strategy")


def test_single_stock_is_an_explicit_scope_without_a_portfolio_engine():
    route = resolve_execution("legacy", "single")
    assert route.engine_id is None
    assert route.data_scope == "single_stock"
    assert route.calculation == CalculationPolicy("single_stock", "single")
    assert route.report_kind == "single"


@pytest.mark.parametrize(
    ("model", "kind"),
    [("unknown", "ledger"), ("cash_slots", "rebalance"), ("close_returns", "ledger"), ("shared_cash", "segments")],
)
def test_unsupported_financial_combinations_fail_closed(model, kind):
    with pytest.raises(ValueError, match="invalid calculation policy"):
        CalculationPolicy(model, kind)


@pytest.mark.parametrize(
    ("calculation", "report"),
    [
        (CalculationPolicy("cash_slots", "segments"), "curve"),
        (CASH_LEDGER, "ledger_assessment"),
        (CalculationPolicy("shared_cash", "ledger"), "signal_assessment"),
        (CLOSE_AGGREGATE, "single"),
        (CLOSE_AGGREGATE, "unknown"),
    ],
)
def test_report_sources_cannot_silently_change_the_financial_model(calculation, report):
    with pytest.raises(ValueError, match="incompatible"):
        ExecutionProfile(calculation, report)


def test_registration_detaches_profiles_and_derives_capabilities():
    supplied = dict(ENGINE_REGISTRY["slot_broker"].profiles)
    original = ENGINE_REGISTRY["slot_broker"]
    registration = replace(original, definition=replace(original.definition, profiles=supplied))
    supplied.clear()
    assert registration.supported_modes == {"curve", "assess"}
    assert registration.execution_kinds == {"vectorized", "ledger"}
    assert registration.requires_strategy is True
    with pytest.raises(TypeError):
        registration.profiles["curve"] = registration.profiles["assess"]
    with pytest.raises((FrozenInstanceError, TypeError, AttributeError)):
        registration.requires_strategy = False
    with pytest.raises(FrozenInstanceError):
        registration.profiles["curve"].calculation.kind = "segments"


def _assert_exact(actual, expected):
    if isinstance(expected, pd.DataFrame):
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
    elif isinstance(expected, np.ndarray):
        np.testing.assert_array_equal(actual, expected, strict=True)
    elif is_dataclass(expected):
        assert type(actual) is type(expected)
        for field in fields(expected):
            _assert_exact(getattr(actual, field.name), getattr(expected, field.name))
    elif isinstance(expected, Mapping):
        assert actual.keys() == expected.keys()
        for key in expected:
            _assert_exact(actual[key], expected[key])
    else:
        assert actual == expected


@pytest.mark.parametrize(
    "actual", [np.array([0, 1], dtype=np.int32), np.array([0, 0], dtype=np.int64), np.array([[0, 0]], dtype=np.int32)]
)
def test_exact_comparison_rejects_array_value_dtype_and_shape_drift(actual):
    with pytest.raises(AssertionError):
        _assert_exact(actual, np.array([0, 0], dtype=np.int32))


@pytest.mark.parametrize("portfolio_policy", [CLOSE_AGGREGATE, CASH_AGGREGATE, CASH_LEDGER])
@pytest.mark.parametrize("segments_only", [False, True])
def test_vectorized_finances_depend_on_policy_not_engine_label_or_legacy_report_mode(portfolio_policy, segments_only):
    frame = make_trading_df()
    panel, selection = make_panel_selection({"AAA.SZ": frame}, frame.loc[frame["direction"].ne("")])
    decision = DecisionBatch(
        identity=DecisionIdentity(source="explicit-policy"),
        selection=selection,
        quote_store=panel.quote_store(),
        trade_days=panel.quote_store().trade_days,
    )
    calculation = replace(portfolio_policy, kind="segments") if segments_only else portfolio_policy
    outcomes = []
    for label, mode, legacy_engine in (("first_label", "curve", "legacy"), ("second_label", "assess", "slot")):
        cfg = make_slot_like_cfg(legacy_engine)
        cfg = replace(cfg, run=replace(cfg.run, run_mode=mode))
        request = EngineRequest(
            run_spec=RunSpec(start_time="20240102", end_time="20240104"),
            engine_spec=EngineSpec(
                engine_id=label,
                calculation=calculation,
                runtime_config=EngineRuntimeConfig.from_app_config(cfg),
                strategy_spec=get_strategy_spec(module=DummyStrategy()),
            ),
            decision=decision,
            execution_policy=get_execution_policy(cfg),
            risk_policy=get_strategy_risk_config(module=DummyStrategy()),
            services=EngineServices(),
        )
        outcomes.append(VectorizedPreset(label, portfolio_policy).run(request))
    _assert_exact(outcomes[0].execution, outcomes[1].execution)
    _assert_exact(outcomes[0].assessment_source, outcomes[1].assessment_source)
    expected_type = LedgerExecutionArtifacts if calculation.kind == "ledger" else VectorizedExecutionArtifacts
    assert isinstance(outcomes[0].execution, expected_type)
    assert (outcomes[0].execution.equity_curve is None) is segments_only
    assert outcomes[0].execution.trading_frames


def test_vectorized_policy_mismatch_is_rejected_before_financial_work(monkeypatch):
    monkeypatch.setattr("backtest.engines.vectorized.build_trade_segments", lambda **kwargs: pytest.fail("allocated"))
    request = SimpleNamespace(
        engine_spec=SimpleNamespace(engine_id="opaque", calculation=CASH_AGGREGATE), decision=object()
    )
    with pytest.raises(DataValidationError, match="calculation policy does not match"):
        VectorizedPreset("opaque", CLOSE_AGGREGATE).run(request)


@pytest.mark.parametrize("engine", ["legacy", "broker"])
def test_assessment_requires_the_prepared_report_source(engine):
    context = SimpleNamespace(execution=resolve_execution(engine, "assess"))
    with pytest.raises(DataValidationError, match="requires an explicit"):
        project_assessment_summary(
            context, assessment_source=None, engine_id=engine, assess_stock_count=0, topn_summary_df=None
        )
