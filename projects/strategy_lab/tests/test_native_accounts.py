"""Native catalogs use the shared runner; direct framework execution is the oracle."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest
from projects.strategy_lab.tests.test_engine_equivalence import _full_cross_section_fixture
from projects.strategy_lab.tests.test_native_generation import execute_probe, probe_frame
from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

from strategy_lab.candidates import open_candidates
from strategy_lab.engine import EngineSession, bind_program_config, load_profile, preflight_descriptor
from strategy_lab.executor import run_batch
from strategy_lab.identity import file_sha256
from strategy_lab.native_generation import audit_native, generate_native
from strategy_lab.native_module import NativeModuleProgram
from strategy_lab.similarity import screen_run

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT.parents[1] / "research/strategy_lab/workloads/native_account_demo/module.py"


def candidate_rows(batch):
    with sqlite3.connect(batch / "candidates.sqlite") as db:
        return list(db.execute("SELECT * FROM candidates ORDER BY seq"))


def test_multiple_instances_resume_counts_constraints_and_inactive_grid(tmp_path):
    batch = tmp_path / "resumed"
    first = generate_native(SOURCE, batch, count=8, seed=7, variants_per_assembly=3, max_proposals=2)
    assert first["counts"]["assembly_accepted"] == 2
    assert first["counts"]["accepted"] == 6
    assert first["status"] == "interrupted"
    done = generate_native(SOURCE, batch, count=8, seed=7, variants_per_assembly=3, resume=True)
    generate_native(SOURCE, tmp_path / "whole", count=8, seed=7, variants_per_assembly=3)
    assert candidate_rows(batch) == candidate_rows(tmp_path / "whole")
    assert done["requested_count"] == 8 and done["requested_instance_count"] == 24
    audited = audit_native(batch)
    assert audited["unique_assemblies"] == 8 and audited["unique_parameter_instances"] == 24
    for row in candidate_rows(batch):
        assert json.loads(row[4])["unused"] == 10
    program = NativeModuleProgram(SOURCE)
    options = list(program.parameter_options(program.module.DEFAULT_SELECTION, 7))
    assert len(options) == 6 and all("unused" not in option for option in options)
    with pytest.raises(ValueError, match="changed"):
        generate_native(SOURCE, batch, count=8, seed=7, variants_per_assembly=2, resume=True)


def test_insufficient_instances_are_atomic_recorded_and_resumable(tmp_path):
    with pytest.raises(ValueError, match="insufficient legal instances"):
        generate_native(SOURCE, tmp_path / "batch", count=1, variants_per_assembly=7)
    manifest = json.loads((tmp_path / "batch" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["accepted"] == manifest["counts"]["assembly_accepted"] == 0
    assert manifest["status"] == "exhausted"
    with sqlite3.connect(tmp_path / "batch" / "candidates.sqlite") as db:
        shortfalls = list(db.execute("SELECT valid_instances,requested_instances FROM shortfalls"))
        assert len(shortfalls) == manifest["raw_capacity"] and set(shortfalls) == {(6, 7)}
        assert db.execute("SELECT COUNT(*) FROM assemblies").fetchone()[0] == 0


def direct_framework(cfg, program, selection, values):
    """Bypass the new adapter and its native compiler, using the native factory."""
    from backtest.context import RunControl, prepare_backtest
    from backtest.orchestration import run_prepared_backtest
    from config.app_config import config_cache_scope
    from core.contracts.execution import get_execution_policy
    from strategies.api import LoadedStrategyDescriptor

    cfg = bind_program_config(cfg, program)
    strategy = program.module.build_strategy(selection, values)
    descriptor = LoadedStrategyDescriptor.build(module_path=program.owner, strategy=strategy, module=program.module)
    requirements = preflight_descriptor(descriptor, cfg)
    with config_cache_scope(cfg):
        prepared = prepare_backtest(
            cfg=cfg,
            spec=descriptor.spec,
            risk_cfg=descriptor.risk_control,
            execution_policy=get_execution_policy(cfg),
            artifact_policy="none",
            strategy=strategy,
            strategy_descriptor=descriptor,
            requirements=requirements,
        )
        return run_prepared_backtest(prepared, control=RunControl(), logger=None, run_id="direct-native-oracle")


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker"])
@pytest.mark.parametrize("transform", ["rank", "reverse_rank", "neutralize", "custom"])
def test_native_adapter_matches_direct_main_framework_full_financial_digest(tmp_path, engine, transform):
    profile = _full_cross_section_fixture(tmp_path / "data")
    values = json.loads(profile.read_text(encoding="utf-8"))
    values["config_overrides"]["portfolio.engine"] = engine
    profile.write_text(json.dumps(values), encoding="utf-8")
    cfg, _ = load_profile(profile, output_root=tmp_path / "runtime")
    program = NativeModuleProgram(SOURCE)
    selection = {
        **program.module.DEFAULT_SELECTION,
        "transform": transform,
        "market": "admission_and_exit",
        "risk": "drawdown",
    }
    compiled = program.compile(selection, {})
    candidate = {
        "candidate_id": compiled["candidate_id"],
        "parameters": {
            "selection": selection,
            "values": compiled["parameters"],
            **{key: compiled[key] for key in ("assembly_id", "contract_hash", "plan_hash")},
        },
    }
    session = EngineSession(
        cfg,
        program,
        tmp_path / "session",
        feature_cache_bytes=1024**2,
        raw_cache_bytes=1024**2,
        export_observations=True,
    )
    try:
        actual = session.execute(candidate, include_result=True)
        expected = direct_framework(cfg, program, selection, compiled["parameters"])
        assert actual["status"] == "completed"
        assert financial_digest_from_result(actual["_run_result"])[0] == financial_digest_from_result(expected)[0]
        assert actual["feature_cache"]["disabled"] and session.features is None
        assert actual["observations"]["returns_count"] > 20
        assert "drawdown_risk" in actual["strategy_evidence"]["configured_capabilities"]
        # Repeated execution creates a separate strategy/context and exactly the same account.
        again = session.execute(candidate, include_result=True)
        assert financial_digest_from_result(again["_run_result"])[0] == financial_digest_from_result(expected)[0]
    finally:
        session.close()


def test_native_feature_and_signal_oracle_market_gate_and_sample_order():
    from backtest.panel_native import ColumnStore, PanelView, PricePanel, apply_cross_section

    program = NativeModuleProgram(SOURCE)
    frame = probe_frame()
    selection = {**program.module.DEFAULT_SELECTION, "sample": "qualified"}
    compiled = program.compile(selection, {"minimum_volume": 10500.0})
    descriptor = compiled["descriptor"]
    panel, features, _ = execute_probe(descriptor, frame)
    ordered = frame.sort_values(["stock_code", "trade_date"], kind="stable")
    oracle = ordered.groupby("stock_code", sort=False)["close"].pct_change(periods=4, fill_method=None).to_numpy()
    np.testing.assert_allclose(features.columns["momentum"], oracle, rtol=0, atol=0, equal_nan=True)
    work = ordered.copy()
    work["momentum"] = oracle
    mask = work["volume"] >= 10500
    expected = work.loc[mask].groupby("trade_date", sort=False)["momentum"].rank(method="average", pct=True)
    store = ColumnStore(panel)
    store.register_features(features)
    apply_cross_section(
        panel, store, descriptor.advanced.cross_section_specs, plan=descriptor.plan.shared_plan.cross_section_plan
    )
    np.testing.assert_allclose(
        PanelView(panel, store).column("priority")[mask], expected.to_numpy(), rtol=0, atol=0, equal_nan=True
    )
    after = work.groupby("trade_date", sort=False)["momentum"].rank(method="average", pct=True)[mask]
    assert not np.allclose(expected.to_numpy(), after.to_numpy(), equal_nan=True)
    # Admission and explicit market exit have separate effects on the same rows.
    base = PricePanel.from_frame(frame)
    for market, expected_sell in (("admission", False), ("admission_and_exit", True)):
        local = ColumnStore(base)
        local.register_features(
            type(features)(
                columns={
                    "momentum": np.full(base.row_count, 0.1),
                    "priority": np.ones(base.row_count),
                    "qualified": np.ones(base.row_count, dtype=bool),
                    "market_change": np.full(base.row_count, -0.5),
                }
            )
        )
        signals = program.module.build_signals(
            {**selection, "market": market}, PanelView(base, local), compiled["parameters"]
        )
        assert not signals.buy_raw.any()
        assert bool(signals.sell_raw.all()) is expected_sell


def test_native_worker_resume_screen_replay_and_source_unchanged(tmp_path):
    batch = tmp_path / "batch"
    generate_native(SOURCE, batch, count=3, seed=3, variants_per_assembly=2)
    profile = _full_cross_section_fixture(tmp_path / "data")
    origin_hash = file_sha256(batch / "candidates.sqlite")
    run = tmp_path / "run"
    # The complete tiny fixture uses <256 MiB per worker; no market workload is
    # reduced or memory protection disabled by this fixture-specific budget.
    options = {"worker_memory_mb": 256, "feature_cache_mb": 0, "export_observations": True}
    first = run_batch(batch, profile, run, max_tasks=1, **options)
    if first["status"] == "blocked_memory":
        pytest.skip(f"actual host admission retained every task: {first}")
    assert first["status"] == "paused_limit" and first["counts"]["done"] == 1
    done = run_batch(batch, profile, run, resume=True, **options)
    assert done["counts"]["done"] == 6 and done["counts"]["failed"] == 0
    selected = screen_run(run, tmp_path / "selected", enabled=True, min_trades=0, threshold=0.8)
    assert 1 <= selected["retained"] <= 6
    replay = tmp_path / "replay"
    first_replay = run_batch(batch, profile, replay, selection=tmp_path / "selected", max_tasks=1, **options)
    assert first_replay["counts"]["done"] == 1
    result = run_batch(batch, profile, replay, selection=tmp_path / "selected", resume=True, **options)
    assert result["counts"]["done"] == selected["retained"]
    assert file_sha256(batch / "candidates.sqlite") == origin_hash
    with open_candidates(batch).snapshot() as db:
        assert db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 6
