from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from core.exceptions import StrategyError
from strategies.api import BaseStrategy, FeatureBatch, LoadedStrategyDescriptor, TargetWeightContext
from strategies.authoring.requirements import RuntimeEnvironment, resolve_strategy_requirements
from strategies.protocol import StrategyPlan
from strategies.target_weights import ResolvedPortfolioPolicy

pytestmark = pytest.mark.unit


class CustomStrategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "portfolio_construction": {"mode": "target_weight"},
    }
    TARGET_WEIGHT_INPUT_FIELDS = ("close",)

    def compute_features(self, panel):
        return FeatureBatch(columns={"eligible": np.ones(panel.row_count, dtype=bool)})

    def build_target_weights(self, context):
        if context.cash < 100:
            return None
        return {"AAA.SZ": 0.3}


def _descriptor(strategy):
    return LoadedStrategyDescriptor.build(module_path="tests.dynamic_fixture", strategy=strategy)


def test_dynamic_plan_loads_without_slots_or_signals_and_owns_provider():
    descriptor = _descriptor(CustomStrategy())
    plan = descriptor.plan
    assert descriptor.spec.top_n == 0
    assert descriptor.spec.sort_spec == ()
    assert plan.signal_stage is None
    assert plan.uses_target_weights
    assert plan.output_boundaries.raw_signal == ()
    assert plan.output_boundaries.selection == ("target_weights",)
    assert plan.mode_contract["input_fields"] == ("close",)
    assert "compute_signals" not in descriptor.requirements.required_hooks
    context = TargetWeightContext(pd.Timestamp("2025-01-02"), pd.DataFrame(), cash=100, equity=100)
    assert plan.execute_target_weights(context) == {"AAA.SZ": 0.3}
    assert plan.execute_target_weights(TargetWeightContext(context.trade_date, pd.DataFrame())) is None


def test_declarative_provider_uses_same_absolute_allocation_contract():
    class Declarative(CustomStrategy):
        STRATEGY_META = deepcopy(CustomStrategy.STRATEGY_META)
        STRATEGY_META["portfolio_construction"] = {
            "mode": "target_weight",
            "allocation_method": "equal_weight",
            "target_exposure": 0.3,
        }
        build_target_weights = None

    descriptor = _descriptor(Declarative())
    context = TargetWeightContext(
        pd.Timestamp("2025-01-02"),
        pd.DataFrame({"stock_code": ["AAA.SZ", "BBB.SZ"], "eligible": [True, True]}),
        policy=ResolvedPortfolioPolicy(0.8, 0.2, 0.5),
    )
    assert descriptor.plan.execute_target_weights(context) == {"AAA.SZ": 0.15, "BBB.SZ": 0.15}
    assert descriptor.plan.mode_contract["input_fields"] == ("eligible",)
    assert "build_target_weights" not in descriptor.requirements.required_hooks


@pytest.mark.parametrize(
    "extra",
    [
        {"execution_mode": "single"},
        {"execution_mode": "fixed_rebalance"},
        {"portfolio_num_j": 1},
        {"sort_spec": ["-score"]},
        {"portfolio_construction": {"mode": "target_weight", "allocation_method": "equal_weight"}},
    ],
)
def test_dynamic_metadata_conflicts_fail_before_execution(extra):
    strategy = CustomStrategy()
    strategy.STRATEGY_META = {**CustomStrategy.STRATEGY_META, **extra}
    with pytest.raises((ValueError, RuntimeError)):
        _descriptor(strategy)


def test_dynamic_provider_and_signal_conflict_is_rejected():
    strategy = CustomStrategy()
    strategy.compute_signals = lambda panel: None
    with pytest.raises(ValueError, match="signal_conflict"):
        _descriptor(strategy)


def test_provider_failures_are_not_interpreted_as_no_new_target():
    class Invalid(CustomStrategy):
        def build_target_weights(self, context):
            return []

    class Broken(CustomStrategy):
        def build_target_weights(self, context):
            raise ValueError("broken formula")

    context = TargetWeightContext(pd.Timestamp("2025-01-02"), pd.DataFrame())
    with pytest.raises(StrategyError, match="mapping or None"):
        _descriptor(Invalid()).plan.execute_target_weights(context)
    with pytest.raises(ValueError, match="broken formula"):
        _descriptor(Broken()).plan.execute_target_weights(context)


def test_default_runtime_still_rejects_unconnected_dynamic_capability():
    descriptor = _descriptor(CustomStrategy())
    requirements = resolve_strategy_requirements(
        spec=descriptor.spec,
        strategy=descriptor.strategy,
        advanced_spec=descriptor.advanced,
        runtime=RuntimeEnvironment.standard_v1(panel_source="parquet"),
    )
    assert not requirements.ready
    assert any(issue.code == "runtime_capability_unavailable" for issue in requirements.issues)


def test_dynamic_plan_identity_includes_construction_constraints():
    original = _descriptor(CustomStrategy())
    modified = CustomStrategy()
    modified.STRATEGY_META = deepcopy(CustomStrategy.STRATEGY_META)
    modified.STRATEGY_META["portfolio_construction"]["max_positions"] = 3
    changed = _descriptor(modified)
    assert original.contract_hash != changed.contract_hash
    assert original.plan.plan_hash != changed.plan.plan_hash
    with pytest.raises(TypeError):
        changed.plan.mode_contract["portfolio_construction"]["max_positions"] = 100
    serialized = changed.plan.to_dict()
    assert isinstance(serialized["shared_plan"]["mode_contract"]["input_fields"], list)
    json.dumps(serialized, allow_nan=False)


@pytest.mark.parametrize(
    "field, value",
    [
        ("source_hash", "incorrect"),
        ("portfolio_construction", {"mode": "target_weight", "target_exposure": 0.1}),
        ("input_fields", ["future_close"]),
        ("account_feedback", "next_open"),
    ],
)
def test_dynamic_compile_rejects_shared_contract_mismatch(field, value):
    strategy = CustomStrategy()
    descriptor = _descriptor(strategy)
    contract = descriptor.plan.shared_plan.to_dict()["mode_contract"]
    if field == "portfolio_construction":
        contract[field].update(value)
    else:
        contract[field] = value
    shared_plan = replace(descriptor.plan.shared_plan, mode_contract=contract)

    with pytest.raises(StrategyError, match="mode_contract does not match"):
        StrategyPlan.compile(
            module_path=descriptor.module_path,
            strategy=strategy,
            execution_mode="panel",
            contract_hash=descriptor.contract_hash,
            shared_plan=shared_plan,
        )


def test_dynamic_compile_validates_shared_contract_without_executing_or_relowering(monkeypatch):
    import strategies.plan_lowering as lowering

    class CompileOnly(CustomStrategy):
        def build_target_weights(self, context):
            raise AssertionError("compilation must not execute the target formula")

    strategy = CompileOnly()
    descriptor = _descriptor(strategy)

    def fail_lowering(**kwargs):
        pytest.fail("validating supplied shared metadata must not recompile the feature graph")

    monkeypatch.setattr(lowering, "lower_strategy_plan", fail_lowering)
    plan = StrategyPlan.compile(
        module_path=descriptor.module_path,
        strategy=strategy,
        execution_mode="panel",
        contract_hash=descriptor.contract_hash,
        shared_plan=descriptor.plan.shared_plan,
    )

    assert plan.shared_plan is descriptor.plan.shared_plan
    assert plan.uses_target_weights


def test_feature_entrypoint_keeps_prefix_causality_without_precomputing_targets(monkeypatch, tmp_path):
    import data.market_panel as market_panel
    from backtest.runners.batch import run_backtest_all_stocks, run_target_weight_features
    from config import apply_config_overrides, get_config
    from core.contracts.execution import get_execution_policy
    from core.exceptions import ConfigurationError
    from strategies.api import build_shared_panel_feature_graph
    from tests.support.backtest_execution import build_test_context

    class FeatureStrategy(CustomStrategy):
        STRATEGY_META = {
            **CustomStrategy.STRATEGY_META,
            "cross_section_specs": [{"source_col": "score", "output_col": "rank", "method": "rank"}],
        }

        def compute_features(self, panel):
            return FeatureBatch(columns={"score": panel.column("close").copy()})

        def build_target_weights(self, context):
            raise AssertionError("account decisions must not execute during feature computation")

    FeatureStrategy.FEATURE_GRAPH = build_shared_panel_feature_graph(
        FeatureStrategy, graph_id="dynamic_feature_fixture", input_names=("close",), output_names=("score",)
    )
    strategy = FeatureStrategy()
    descriptor = _descriptor(strategy)
    dates = pd.bdate_range("2025-01-02", periods=4)
    frame = pd.DataFrame(
        [
            {
                "stock_code": code,
                "stock_name": f"Fixture {code}",
                "trade_date": day,
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price,
                "volume": 10_000.0,
            }
            for code, price in (("000001.SZ", 10.0), ("000002.SZ", 20.0))
            for day in dates
        ]
    )
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "panel.daily_fields": (),
            "backtest.offset_days": 0,
            "performance.kernel_threads": 1,
            "panel.source": "parquet",
            "portfolio.engine": "target_weight",
            "run.exec_sell_timing": "next_open",
            "panel.path": str(tmp_path / "fixture_panel.parquet"),
            "backtest.exclude_st": False,
            "backtest.universe_prefixes": (),
        },
    )
    ctx = build_test_context(
        cfg=cfg,
        spec=descriptor.spec,
        strategy=strategy,
        strategy_descriptor=descriptor,
        execution_policy=get_execution_policy(cfg),
        stock_code_list=("000001.SZ", "000002.SZ"),
    )
    loaded = frame
    monkeypatch.setattr(market_panel, "read_price_panel", lambda *args, **kwargs: loaded.copy(deep=True))
    original_panel, original_store, _, _ = run_target_weight_features("20250102", "20250107", ctx=ctx)
    np.testing.assert_array_equal(original_store.column("rank"), [2, 2, 2, 2, 1, 1, 1, 1])
    with pytest.raises(ConfigurationError, match="decision kind"):
        run_backtest_all_stocks("20250102", "20250107", ctx=ctx)
    cutoff = dates[1]
    for mutated in (frame.loc[frame.trade_date <= cutoff].copy(), frame.copy()):
        future = mutated.trade_date > cutoff
        mutated.loc[future, ["open", "high", "low", "close"]] *= 10
        loaded = mutated
        panel, store, _, _ = run_target_weight_features("20250102", "20250107", ctx=ctx)
        old_rows = original_panel.columns["trade_date"] <= np.datetime64(cutoff)
        new_rows = panel.columns["trade_date"] <= np.datetime64(cutoff)
        for name in ("score", "rank"):
            np.testing.assert_array_equal(original_store.column(name)[old_rows], store.column(name)[new_rows])
        np.testing.assert_array_equal(panel.columns["close"], loaded["close"].to_numpy())
