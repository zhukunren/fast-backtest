"""Scale contracts: actual native identities, bounded parallelism and safe recovery."""

from __future__ import annotations

import gc
import json
import sqlite3
import weakref
from pathlib import Path

import numpy as np
import psutil
import pytest
from projects.strategy_lab.tests.test_native_generation import execute_probe, probe_frame

from strategy_lab.native_generation import generate_native
from strategy_lab.native_module import NativeModuleProgram
from strategy_lab.native_resources import supervise_native

PROJECT = Path(__file__).resolve().parents[1]
MILLION = PROJECT / "src/strategy_lab/templates/native_million.py"


def test_million_source_has_distinct_code_shapes_and_no_parameter_padding():
    program = NativeModuleProgram(MILLION)
    assert program.capacity == 1585920 and program.grid == {}
    for names, expected in (
        (program.module.ENTRY_NAMES, 20),
        (program.module.EXIT_NAMES, 8),
        (program.module.SCORE_NAMES, 8),
    ):
        assert len(names) == len({program.functions.shape(name, tuple(program.defaults)) for name in names}) == expected


def test_cached_native_lowering_has_exact_original_identities_and_owned_hooks():
    cached = NativeModuleProgram(MILLION)
    plain = NativeModuleProgram(MILLION, compile_cache=False)
    for index in range(80):
        selection = cached.selection(index, 42)
        a, b = cached.compile(selection, {}), plain.compile(selection, {})
        for name in ("candidate_id", "assembly_id", "contract_hash", "plan_hash", "structure", "description"):
            assert a[name] == b[name]
        assert a["descriptor"].plan.to_dict() == b["descriptor"].plan.to_dict()
        assert a["descriptor"].plan.feature_stage.__self__ is a["descriptor"].strategy
        assert a["descriptor"].plan.shared_plan.feature_plan.hook.__self__ is a["descriptor"].strategy
    assert cached.compilation_context.hits >= 80
    candidate = cached.compile(cached.module.DEFAULT_SELECTION, {})
    instance = weakref.ref(candidate["descriptor"].strategy)
    del candidate, a, b
    gc.collect()
    assert instance() is None
    assert all(
        getattr(plan.feature_plan.hook, "__self__", None) is None
        for plan in cached.compilation_context.templates.values()
    )


def test_every_new_feature_and_decision_family_preserves_prefix_and_inputs():
    cached, plain = NativeModuleProgram(MILLION), NativeModuleProgram(MILLION, compile_cache=False)
    frame = probe_frame()
    cutoff = sorted(frame["trade_date"].unique())[60]
    prefix = frame.loc[frame["trade_date"].le(cutoff)]
    for index, entry in enumerate(cached.module.ENTRY_NAMES):
        selection = {
            "entry": [entry],
            "join": "all",
            "exit": cached.module.EXIT_NAMES[index % 8],
            "score": cached.module.SCORE_NAMES[index % 8],
            "risk": "drawdown",
        }
        a, b = cached.compile(selection, {})["descriptor"], plain.compile(selection, {})["descriptor"]
        panel, features, signals = execute_probe(a, frame)
        _, oracle_features, oracle_signals = execute_probe(b, frame)
        _, short_features, short = execute_probe(a, prefix)
        mask = panel.columns["trade_date"] <= cutoff
        for name in features.columns:
            np.testing.assert_array_equal(features.columns[name], oracle_features.columns[name])
            np.testing.assert_array_equal(features.columns[name][mask], short_features.columns[name])
        for left, right in (
            (signals.buy_raw, oracle_signals.buy_raw),
            (signals.sell_raw, oracle_signals.sell_raw),
            (signals.columns["score"], oracle_signals.columns["score"]),
            (signals.buy_raw[mask], short.buy_raw),
            (signals.sell_raw[mask], short.sell_raw),
            (signals.columns["score"][mask], short.columns["score"]),
        ):
            np.testing.assert_array_equal(left, right)


def test_resume_verifies_all_payloads_without_recompiling_the_prefix(tmp_path, monkeypatch):
    monkeypatch.setattr("strategy_lab.runtime_guard.runtime_identity", lambda: {"fixture": 1})
    source = tmp_path / "module.py"
    source.write_bytes(MILLION.read_bytes())
    batch = tmp_path / "batch"
    generate_native(source, batch, count=60, seed=42, max_proposals=20)
    called = []
    original = NativeModuleProgram.compile

    def counted(self, selection, overrides):
        called.append(selection)
        return original(self, selection, overrides)

    monkeypatch.setattr(NativeModuleProgram, "compile", counted)
    assert generate_native(source, batch, count=60, seed=42, resume=True)["counts"]["accepted"] == 60
    assert len(called) == 40
    receipt = json.loads((batch / "recovery_verification.json").read_text(encoding="utf-8"))
    assert receipt["verified_content_rows"] == 20 and receipt["recompiled_prefix_rows"] == 0
    assert receipt["assembly_payload_digest_checked"]
    # A changed description must fail even on the cheap recovery path.
    with sqlite3.connect(batch / "candidates.sqlite") as db:
        db.execute(
            "UPDATE assemblies SET description_json='{}' WHERE assembly_id=(SELECT assembly_id FROM candidates WHERE seq=1)"
        )
    with pytest.raises(ValueError, match="digest"):
        generate_native(source, batch, count=60, seed=42, resume=True)


def test_resource_denial_preserves_an_existing_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr("strategy_lab.runtime_guard.runtime_identity", lambda: {"fixture": 1})
    source = tmp_path / "module.py"
    source.write_bytes(MILLION.read_bytes())
    batch = tmp_path / "batch"
    first = generate_native(source, batch, count=40, seed=42, max_proposals=20)
    denied = supervise_native(
        "generate", source=source, output=batch, count=40, seed=42, resume=True, workers=2, memory_budget_mb=64
    )
    assert denied["status"] == "blocked_memory" and denied["resumable_checkpoint"]
    assert denied["counts"] == first["counts"]
    assert generate_native(source, batch, count=40, seed=42, resume=True)["counts"]["accepted"] == 40


def test_parallel_compilation_and_full_audit_are_order_exact(tmp_path):
    source = tmp_path / "module.py"
    source.write_bytes(MILLION.read_bytes())
    serial = tmp_path / "serial"
    generate_native(source, serial, count=200, seed=91)
    parallel = tmp_path / "parallel"
    result = supervise_native("generate", source=source, output=parallel, count=200, seed=91, workers=2)
    if result["status"] == "blocked_memory":
        pytest.skip(f"native admission retained checkpoint: {result}")
    assert result["status"] == "completed"
    for name in ("candidate_digest", "assembly_digest"):
        original = json.loads((serial / "manifest.json").read_text(encoding="utf-8"))
        assert result[name] == original[name]
    audited = supervise_native("audit", output=parallel, workers=2)
    assert audited["status"] == "passed" and audited["rows_reconstructed_and_compiled"] == 200


def test_supervisor_terminates_a_real_over_budget_compiler(tmp_path):
    import subprocess
    import sys

    if psutil.virtual_memory().available < 1024**3:
        pytest.skip("host has less than 1 GiB available for the bounded memory-termination fixture")
    source = tmp_path / "memory_fixture.py"
    source.write_text(
        """
import time
import numpy as np
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch
MODULE_SPEC={"kind":"native_composition","schema_version":1,"authoring_status":"ready","name":"memory_fixture","choices":{},"parameter_grid":{}}
STRATEGY_META={"strategy_contract_version":"2.0","execution_mode":"panel","feature_scope":"stock","name":"memory_fixture","required_fields":["trade_date","stock_code","open","high","low","close","volume"],"sort_spec":["-score"],"portfolio_num_j":1,"portfolio_num_i":1}
def accept_selection(selection,parameters): return True
def describe_selection(selection,parameters): return {"assembly":{"function":"build_strategy"}}
def build_strategy(selection,parameters): return Strategy()
class Strategy(BaseStrategy):
    STRATEGY_META=STRATEGY_META
    def __init__(self):
        self.scratch=np.ones(75000000,dtype=float)
        time.sleep(1)
    def compute_features(self,panel): return FeatureBatch(columns={})
    def compute_signals(self,panel): return SignalBatch(buy_raw=np.zeros(panel.row_count,dtype=bool),sell_raw=np.zeros(panel.row_count,dtype=bool),columns={"score":np.zeros(panel.row_count)})
""",
        encoding="utf-8",
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-m",
            "strategy_lab",
            "generate-module",
            "--source",
            str(source),
            "--output",
            str(tmp_path / "budget"),
            "--count",
            "1",
            "--workers",
            "1",
            "--memory-budget-mb",
            "512",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert completed.returncode == 2
    result = json.loads(completed.stdout)
    if result["resource_policy"]["admitted_workers"] == 0:
        pytest.skip("host memory/commit admission cannot launch the 512 MiB termination fixture")
    assert result["status"] == "blocked_memory"
    assert not result.get("counts", {}).get("accepted", 0)
    assert result["resource_policy"]["requested_workers"] == 1
    assert result["resource_policy"]["admitted_workers"] == 1
    assert result["resource_policy"]["sampled_peak_job_rss_bytes"] > 512 * 1024**2


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker"])
def test_compilation_reuse_is_financially_exact_in_all_signal_engines(tmp_path, monkeypatch, engine):
    import logging

    from backtest.context import RunControl, prepare_backtest
    from backtest.orchestration import run_prepared_backtest
    from config.app_config import config_cache_scope
    from core.contracts.execution import get_execution_policy
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    from strategy_lab.cli import fixture
    from strategy_lab.engine import load_profile, preflight_descriptor

    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SAMPLE_DATA_DIR", raising=False)
    profile = Path(fixture(tmp_path / "data")["profile"])
    raw = json.loads(profile.read_text(encoding="utf-8"))
    raw["config_overrides"]["portfolio.engine"] = engine
    profile.write_text(json.dumps(raw), encoding="utf-8")
    cfg, _ = load_profile(profile, output_root=tmp_path / "runtime")
    selection = {
        "entry": ["efficient_trend"],
        "join": "all",
        "exit": "exit_momentum",
        "score": "score_efficient",
        "risk": "drawdown",
    }
    results = []
    for enabled in (False, True):
        program = NativeModuleProgram(MILLION, compile_cache=enabled)
        loaded = program.compile(selection, {})["descriptor"]
        requirements = preflight_descriptor(loaded, cfg)
        with config_cache_scope(cfg):
            prepared = prepare_backtest(
                cfg=cfg,
                spec=loaded.spec,
                risk_cfg=loaded.risk_control,
                execution_policy=get_execution_policy(cfg),
                artifact_policy="none",
                strategy=loaded.strategy,
                strategy_descriptor=loaded,
                requirements=requirements,
            )
            results.append(
                run_prepared_backtest(
                    prepared, control=RunControl(), logger=logging.getLogger(__name__), run_id="native_cache_exact"
                )
            )
    assert results[0].payload.metrics is not None
    assert financial_digest_from_result(results[0])[0] == financial_digest_from_result(results[1])[0]
