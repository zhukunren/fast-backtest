from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from tools._support.performance import rewrite_acceptance_stage_observer as telemetry
from tools._support.performance.rewrite_acceptance_capture_web_runner import _build_worker_spec
from tools._support.performance.rewrite_acceptance_capture_web_worker import _WEB_WORKER_SCRIPT


def legacy_fixture():
    observer = telemetry.StageObserver()
    node = SimpleNamespace(node_id="one_batch", scope="stock")
    columns = object()
    module = ModuleType("backtest.engines.panel_wave_executor")
    module._invoke_feature_node = lambda *args: columns

    class Wave:
        workers = 1
        executor = None
        descriptor = SimpleNamespace(
            plan=SimpleNamespace(feature_graph=SimpleNamespace(topological_nodes=lambda: (node,)))
        )

        def _node_blocks(self, panel, node):
            return [(0, 1)]

        def execute_feature_node(self, panel, store, node):
            for _ in self._node_blocks(panel, node):
                module._invoke_feature_node(panel, store, node)

        def execute_feature_graph(self, panel):
            for current in self.descriptor.plan.feature_graph.topological_nodes():
                self.execute_feature_node(panel, None, current)
            return columns

    module.PanelWaveExecutor = Wave
    observer.patch_module(module)
    decision = ModuleType("backtest.engines.decision_program_executor")

    class Decision:
        def __init__(self):
            self.timings = {}

        def compute_features(self, panel):
            return Wave().execute_feature_graph(panel)

    decision.DecisionProgramExecutor = Decision
    observer.patch_module(decision)
    return observer, Decision(), Wave, columns


def test_closed_serial_observation_measures_real_zero_without_changing_output():
    observer, decision, _, columns = legacy_fixture()
    assert decision.compute_features(SimpleNamespace(row_count=8)) is columns
    evidence = observer.evidence()
    assert evidence["values"][telemetry.NODE_FIELD] == 1
    assert all(evidence["values"][field] == 0 for field in telemetry.PARALLEL_FIELDS)
    assert evidence["values"] == decision.timings
    assert evidence["units"][telemetry.NODE_FIELD] == "count"
    assert [e["event"] for e in evidence["events"]].count("task_invoke") == 1
    assert evidence["events"][-1] == {"event": "features_exit", "complete": True}


def test_missing_observation_does_not_supply_zero():
    observer = telemetry.StageObserver()
    with pytest.raises(RuntimeError, match="no complete measured"):
        observer.evidence()
    assert observer.values is None


@pytest.mark.parametrize("failure", ["missing_hook", "missing_task", "workers", "node_coverage", "exception"])
def test_incomplete_or_unsupported_phase_fails_closed(failure):
    observer, decision, wave, _ = legacy_fixture()
    if failure == "missing_hook":
        observer.hooks.remove("legacy_task")
    elif failure == "missing_task":
        wave.execute_feature_node = lambda *args: None
    elif failure == "workers":
        wave.workers = 2
    elif failure == "node_coverage":
        wave.execute_feature_node = lambda self, *args: self._node_blocks(*args[0:1], SimpleNamespace(node_id="bad"))
    else:

        def fail(*args):
            raise ValueError("product failure")

        wave._node_blocks = fail
    with pytest.raises((RuntimeError, ValueError)):
        decision.compute_features(SimpleNamespace(row_count=8))
    assert observer.values is None
    assert not set(telemetry.FIELDS).intersection(decision.timings)


def test_warmup_reset_keeps_measured_phase_counts_independent():
    observer, decision, _, _ = legacy_fixture()
    panel = SimpleNamespace(row_count=8)
    decision.compute_features(panel)
    observer.reset_for_measurement()
    decision.timings.clear()
    decision.compute_features(panel)
    assert observer.evidence()["values"][telemetry.NODE_FIELD] == 1
    assert len(observer.visited) == 1


def test_native_values_are_verified_and_never_overwritten():
    observer = telemetry.StageObserver()
    observer.family = "shared_compiled_plan"
    observer.graph_closed = True
    observer.expected = observer.visited = ["a", "b"]
    observer.dispatches = 1
    observer.hooks = {"phase", "shared_plan", "shared_node", "shared_dispatch", "_stock", "_date", "_submit"}
    native = {field: 0.0 for field in telemetry.PARALLEL_FIELDS}
    native[telemetry.NODE_FIELD] = 2.0
    previous = dict(native)
    observer._finish(native)
    assert native == previous
    assert observer.evidence()["value_origin"] == "native_verified_by_observer"
    observer.reset_for_measurement()
    observer.family = "shared_compiled_plan"
    observer.graph_closed = True
    observer.expected = observer.visited = ["a", "b"]
    observer.dispatches = 1
    native[telemetry.NODE_FIELD] = 99
    with pytest.raises(RuntimeError, match="disagrees"):
        observer._finish(native)
    assert native[telemetry.NODE_FIELD] == 99
    assert observer.values is None


def test_install_does_not_eagerly_import_product_modules(monkeypatch):
    monkeypatch.setattr(sys, "meta_path", list(sys.meta_path))
    for name in telemetry.TARGETS:
        monkeypatch.delitem(sys.modules, name, raising=False)
    observer = telemetry.install()
    assert not observer.hooks
    assert not any(name in sys.modules for name in telemetry.TARGETS)


def test_parallel_entry_is_rejected_in_active_serial_observation():
    observer = telemetry.StageObserver()
    observer.active = True
    with pytest.raises(RuntimeError, match="parallel boundary"):
        observer._forbid_parallel(lambda: None)()
    assert observer.values is None


def test_worker_spec_binds_same_collector_and_rejects_hash_change(tmp_path):
    collector = Path(telemetry.__file__)
    digest = hashlib.sha256(collector.read_bytes()).hexdigest()
    owner = {"name": "a", "baseline": {"source_path": "a.py"}}
    args = dict(
        owner=owner,
        side="baseline",
        case="cold",
        source_root=tmp_path,
        stage_root=tmp_path,
        data_paths={"price_panel": tmp_path / "data.parquet"},
        sample_root=tmp_path,
    )
    _, _, _, default_spec = _build_worker_spec(protocol={}, **args)
    assert "stage_observer_path" not in default_spec
    assert not (tmp_path / "_acceptance_stage_observer.py").exists()
    protocol = {"stage_telemetry": {"contract": telemetry.CONTRACT, "collector_sha256": digest}}
    spec_path, _, _, spec = _build_worker_spec(protocol=protocol, **args)
    assert spec["stage_observer_sha256"] == digest
    assert json.loads(spec_path.read_text())["stage_observer_contract"] == telemetry.CONTRACT
    assert Path(spec["stage_observer_path"]).read_bytes() == collector.read_bytes()
    Path(spec["stage_observer_path"]).write_text("raise AssertionError('unexpected execution')", encoding="utf-8")
    child = subprocess.run(
        [sys.executable, "-c", _WEB_WORKER_SCRIPT, str(spec_path)], cwd=tmp_path, capture_output=True, timeout=30
    )
    assert child.returncode != 0
    assert "Stage observer hash mismatch" in json.loads(Path(spec["capture_path"]).read_bytes())["error"]
    assert not Path(spec["stage_observer_evidence_path"]).exists()
    protocol["stage_telemetry"]["collector_sha256"] = "wrong"
    with pytest.raises(ValueError, match="hash mismatch"):
        _build_worker_spec(protocol=protocol, **args)
    _, _, _, return_only = _build_worker_spec(protocol=protocol, capture_stage_telemetry=False, **args)
    assert "stage_observer_path" not in return_only


def _run_current_feature_stage():
    import numpy as np

    from backtest.engines.decision_program_executor import DecisionProgramExecutor
    from backtest.panel_native import PricePanel
    from strategies.api import load_strategy_descriptor
    from tests.support.panel_native_fixtures import strategy_contract_panel

    descriptor = load_strategy_descriptor("strategies.templates.native_feature_graph_template")
    panel = PricePanel.from_frame(strategy_contract_panel(periods=26))

    def compute():
        timings = {}
        engine = DecisionProgramExecutor(
            descriptor=descriptor,
            strategy=descriptor.strategy,
            spec=descriptor.spec,
            profile_timing=True,
            timings=timings,
        )
        return engine.compute_features(panel), timings

    expected, _ = compute()
    observer = telemetry.install()
    actual, timings = compute()
    assert actual.names == expected.names
    for name in expected.names:
        np.testing.assert_array_equal(actual.column(name), expected.column(name))
    evidence = observer.evidence()
    assert evidence["value_origin"] == "native_verified_by_observer"
    assert evidence["values"] == {name: timings[name] for name in telemetry.FIELDS}
    assert evidence["values"][telemetry.NODE_FIELD] == 2
    assert evidence["events"][-1] == {"event": "features_exit", "complete": True}


def test_observer_verifies_the_current_compiled_graph_without_changing_outputs():
    # Installed hooks live for the lifetime of one replay worker.
    child = subprocess.run(
        [
            sys.executable,
            "-c",
            "from tests.tools.test_rewrite_acceptance_stage_observer import _run_current_feature_stage; _run_current_feature_stage()",
        ],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert child.returncode == 0, child.stderr
