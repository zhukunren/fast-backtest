from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools import rewrite_acceptance as acceptance
from tools._support.performance import rewrite_acceptance_capture_web_runner as web_runner
from tools._support.performance.build_web27_protocol_support import _validate_frozen_owner_inventory
from tools._support.performance.rewrite_acceptance_capture_web_protocol import (
    _stage_web_owner,
    load_web_protocol,
    select_web_protocol_owners,
    verify_measurement_driver,
    verify_source_snapshot,
)
from tools._support.performance.rewrite_acceptance_capture_web_report import _finalize_web_side_report
from tools._support.performance.rewrite_acceptance_freeze import hook_index_symbols


def _protocol(tmp_path: Path) -> tuple[Path, Path, Path]:
    candidate_root = tmp_path / "candidate"
    baseline_root = tmp_path / "baseline"
    for root in (candidate_root, baseline_root):
        owner_dir = root / "web" / "strategy_library" / "alpha"
        owner_dir.mkdir(parents=True)
        (owner_dir / "strategy.py").write_text("class Strategy: pass\n", encoding="utf-8")
        (owner_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")

    data_dir = tmp_path / "frozen" / "data"
    data_dir.mkdir(parents=True)
    files = {
        "price_panel": data_dir / "stock_daily.parquet",
        "panel_manifest_sidecar": data_dir / "stock_daily.manifest.json",
        "stock_universe_sidecar": data_dir / "stock_basic.csv",
        "trade_calendar_sidecar": data_dir / "trade_calendar.csv",
    }
    for role, path in files.items():
        path.write_text(role, encoding="utf-8")

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    owner = {
        "id": "web:alpha",
        "name": "alpha",
        "baseline": {
            "source_path": "web/strategy_library/alpha/strategy.py",
            "config_path": "web/strategy_library/alpha/config.ini",
            "source_sha256": digest(baseline_root / "web/strategy_library/alpha/strategy.py"),
            "effective_window": {"start_time": "20240101", "end_time": "20240131"},
        },
        "candidate": {
            "source_path": "web/strategy_library/alpha/strategy.py",
            "config_path": "web/strategy_library/alpha/config.ini",
            "source_sha256": digest(candidate_root / "web/strategy_library/alpha/strategy.py"),
            "effective_window": {"start_time": "20240101", "end_time": "20240131"},
        },
    }
    protocol = {
        "schema_version": 1,
        "protocol": {"id": "test-web27"},
        "numeric_semantics": {"comparison": "exact"},
        "output_policy": {"required_output_families": []},
        "resource_budget": {
            "minimum_start_available_gib": 0,
            "stop_available_gib": 0,
            "sample_timeout_sec": 5,
            "measurement_environment": {},
        },
        "inputs": {
            "files": [{"role": role, "frozen_path": str(path), "sha256": digest(path)} for role, path in files.items()]
        },
        "owners": [owner],
    }
    protocol_path = tmp_path / "protocol.json"
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    return protocol_path, baseline_root, candidate_root


def test_select_web_protocol_owners_accepts_stable_name_and_rejects_duplicates(tmp_path: Path) -> None:
    protocol_path, _, _ = _protocol(tmp_path)
    protocol = load_web_protocol(protocol_path)

    selected = select_web_protocol_owners(protocol, ["alpha"])

    assert [item["id"] for item in selected] == ["web:alpha"]
    with pytest.raises(ValueError, match="duplicate requested"):
        select_web_protocol_owners(protocol, ["alpha", "web:alpha"])


def test_current_formal_inventory_requires_every_one_of_29_owners():
    owners = [{"kind": "web", "semantic_id": f"web:owner_{i:02}"} for i in range(29)]
    _validate_frozen_owner_inventory({"owners": owners})
    with pytest.raises(ValueError, match="expected 29"):
        _validate_frozen_owner_inventory({"owners": owners[:-1]})


def test_memory_observer_reads_same_metrics_with_only_one_uss_scan():
    from types import SimpleNamespace

    class Process:
        pid = 123
        full_calls = 0

        def children(self, recursive):
            return []

        def memory_info(self):
            return SimpleNamespace(rss=100, wset=120)

        def memory_full_info(self):
            self.full_calls += 1
            return SimpleNamespace(rss=100, wset=120, uss=80)

    process = Process()
    assert web_runner._update_worker_peaks(process, {process.pid: process}, (0, 0, 0)) == (100, 120, 80)
    assert process.full_calls == 1


def test_measurement_driver_hash_is_independent_and_fail_closed(tmp_path):
    source = tmp_path / "observer.py"
    source.write_text("ORIGINAL=1", encoding="utf-8")
    protocol = {
        "measurement_implementation": {
            "root": str(tmp_path),
            "files": [{"path": "observer.py", "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}],
        }
    }
    verify_measurement_driver(protocol, driver_root=tmp_path)
    source.write_text("CHANGED=2", encoding="utf-8")
    with pytest.raises(ValueError, match="driver changed"):
        verify_measurement_driver(protocol, driver_root=tmp_path)


@pytest.mark.parametrize("terminal_status", ["timeout", "deferred_resource", "cancelled"])
def test_worker_result_cannot_override_observer_termination(tmp_path, terminal_status):
    path = tmp_path / "worker.json"
    path.write_text(
        json.dumps({"status": "completed", "financial_digest": "digest", "core_wall_sec": 1}), encoding="utf-8"
    )
    sample = {"status": terminal_status, "returncode": 0}
    web_runner._merge_worker_result(sample, path)
    assert sample["status"] == terminal_status


def test_cancellation_reclaims_known_children_when_popen_has_no_children_api():
    from types import SimpleNamespace

    events = []
    child = SimpleNamespace(pid=2, terminate=lambda: events.append("child"), is_running=lambda: False)
    root = SimpleNamespace(pid=1, children=lambda recursive: [child])
    process = SimpleNamespace(
        pid=1, terminate=lambda: events.append("root"), wait=lambda **kwargs: None, poll=lambda: 0
    )
    web_runner._terminate_process_tree(process, {1: root, 2: child})
    assert events == ["child", "root"]


def test_index_freeze_reads_hook_literals_and_local_constants_outside_metadata():
    source = """
from data.timing_readers import read_index_for_timing as index_reader
def build_time_ok(stock_code):
    index_reader("000001.SH", None)
    code = "000905.SH"
    alias = code
    index_reader(alias, None)
"""
    assert hook_index_symbols(source) == {"000001.SH", "000905.SH"}
    with pytest.raises(ValueError, match="cannot be frozen|no frozen value"):
        hook_index_symbols("def f(code):\n    return read_index_for_timing(code, None)")


@pytest.mark.parametrize("side", ["baseline", "candidate"])
@pytest.mark.parametrize("field", ["source_path", "config_path"])
def test_both_sides_reject_source_and_config_tampering(tmp_path, side, field):
    protocol_path, baseline, candidate = _protocol(tmp_path)
    protocol = load_web_protocol(protocol_path)
    owner = protocol["owners"][0]
    root = baseline if side == "baseline" else candidate
    profile = owner[side]
    profile["config_sha256"] = hashlib.sha256((root / profile["config_path"]).read_bytes()).hexdigest()
    (root / profile[field]).write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="hash does not match protocol"):
        _stage_web_owner(owner=owner, side=side, source_root=root, stage_root=tmp_path / "stage")


def test_source_closure_rejects_dependency_changes_and_empty_manifests(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    dependency = source / "formula.py"
    dependency.write_text("ORIGINAL = 1", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"files": [{"path": "formula.py", "sha256": hashlib.sha256(dependency.read_bytes()).hexdigest()}]}),
        encoding="utf-8",
    )
    protocol = {
        "source": {
            "candidate": {
                "source_files_manifest": str(manifest),
                "source_files_manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
            }
        }
    }
    verify_source_snapshot(protocol, "candidate", source)
    dependency.write_text("CHANGED = 2", encoding="utf-8")
    with pytest.raises(ValueError, match="dependency changed"):
        verify_source_snapshot(protocol, "candidate", source)
    manifest.write_text('{"files": []}', encoding="utf-8")
    protocol["source"]["candidate"]["source_files_manifest_sha256"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="closure is empty"):
        verify_source_snapshot(protocol, "candidate", source)


@pytest.mark.parametrize("cases,runs", [(("cold",), 3), (("cold", "warm"), 2)])
def test_formal_contract_cannot_reduce_cases_or_pair_count(tmp_path, cases, runs):
    protocol_path, baseline, candidate = _protocol(tmp_path)
    protocol = load_web_protocol(protocol_path)
    protocol["acceptance"] = {"required_cases": ["cold", "warm"], "required_paired_runs": 3}
    original = protocol["owners"][0]
    protocol["owners"] = [
        {
            **json.loads(json.dumps(original)),
            "id": "web:" + ("alpha" if i == 0 else f"alpha_{i:02}"),
            "name": "alpha" if i == 0 else f"alpha_{i:02}",
        }
        for i in range(29)
    ]
    protocol["discovery"] = {"owner_count": 29}
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    with pytest.raises(ValueError, match="cold/warm|paired sample"):
        acceptance.capture_web_protocol_pair(
            tmp_path / "result.json",
            protocol_path=protocol_path,
            baseline_root=baseline,
            candidate_root=candidate,
            cases=cases,
            paired_runs=runs,
        )


def test_formal_report_cannot_claim_complete_coverage_for_an_owner_subset(tmp_path):
    protocol_path, baseline, candidate = _protocol(tmp_path)
    protocol = load_web_protocol(protocol_path)
    original = protocol["owners"][0]
    protocol["owners"] = [
        {
            **json.loads(json.dumps(original)),
            "id": "web:" + ("alpha" if i == 0 else f"alpha_{i:02}"),
            "name": "alpha" if i == 0 else f"alpha_{i:02}",
        }
        for i in range(29)
    ]
    protocol["discovery"] = {"owner_count": 29}
    protocol["acceptance"] = {"required_cases": ["cold", "warm"], "required_paired_runs": 3}
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    with pytest.raises(ValueError, match="cannot omit declared owners"):
        acceptance.capture_web_protocol_pair(
            tmp_path / "subset.json",
            protocol_path=protocol_path,
            baseline_root=baseline,
            candidate_root=candidate,
            requested_owners=["alpha"],
            cases=("cold", "warm"),
            paired_runs=3,
        )
    protocol["owners"].pop()
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    with pytest.raises(ValueError, match="exactly 29"):
        load_web_protocol(protocol_path)


def test_observer_reissue_keeps_all_workload_and_gate_fields_exact(tmp_path, monkeypatch):
    from tools import build_web27_protocol as builder

    protocol_path, baseline, candidate = _protocol(tmp_path)
    prior = load_web_protocol(protocol_path)
    original = prior["owners"][0]
    prior["owners"] = [
        {**json.loads(json.dumps(original)), "id": f"web:owner_{i:02}", "name": f"owner_{i:02}"} for i in range(29)
    ]
    prior["discovery"] = {"owner_count": 29}
    prior["source"] = {"baseline": {"root": str(baseline)}, "candidate": {"root": str(candidate)}}
    prior["acceptance"] = {
        "required_cases": ["cold", "warm"],
        "required_paired_runs": 3,
        "noise_extension_paired_runs": 7,
    }
    prior["resource_budget"].update(minimum_start_available_gib=4.5, stop_available_gib=2.0, sample_timeout_sec=240)
    prior["verification"] = {"performance_runs": 20, "financial_comparisons": 10}
    prior["pending_inputs"] = []
    protocol_path.write_text(json.dumps(prior), encoding="utf-8")
    monkeypatch.setattr(
        "tools._support.performance.rewrite_acceptance_capture_web_protocol.verify_source_snapshot", lambda *args: None
    )
    new = builder.reissue_measurement_protocol(protocol_path, tmp_path / "reissued")
    for key in (
        "owners",
        "inputs",
        "source",
        "acceptance",
        "resource_budget",
        "numeric_semantics",
        "output_policy",
        "discovery",
    ):
        assert new[key] == prior[key]
    assert new["verification"]["performance_runs"] == 0
    assert new["measurement_implementation"]["observer_time_subtraction"] is False
    assert new["measurement_implementation"]["poll_sleep_seconds"] == 0.02


def test_extending_to_seven_pairs_keeps_all_original_three_samples(tmp_path, monkeypatch):
    protocol_path, baseline, candidate = _protocol(tmp_path)
    calls = []

    def run(**kwargs):
        calls.append((kwargs["side"], kwargs["pair_index"]))
        return {
            "owner": "web:alpha",
            "case": "cold",
            "side": kwargs["side"],
            "pair_index": kwargs["pair_index"],
            "status": "completed",
            "financial_digest": "same",
            "wall_sec": 1,
            "core_wall_sec": 1,
            "peak_working_set_bytes": 100,
            "peak_uss_bytes": 100,
        }

    monkeypatch.setattr(web_runner, "_run_web_sample", run)
    output = tmp_path / "result.json"
    first = acceptance.capture_web_protocol_pair(
        output,
        protocol_path=protocol_path,
        baseline_root=baseline,
        candidate_root=candidate,
        cases=("cold",),
        paired_runs=3,
    )
    original = first["baseline"]["owners"]["web:alpha"]["cases"]["cold"]["raw_samples"]
    second = acceptance.capture_web_protocol_pair(
        output,
        protocol_path=protocol_path,
        baseline_root=baseline,
        candidate_root=candidate,
        cases=("cold",),
        paired_runs=7,
    )
    assert len(calls) == 14
    assert second["baseline"]["owners"]["web:alpha"]["cases"]["cold"]["raw_samples"][:3] == original


def test_resource_pause_preserves_valid_pairs_and_retries_only_deferred_attempts(tmp_path, monkeypatch):
    protocol_path, baseline, candidate = _protocol(tmp_path)
    calls = []

    def run(**kwargs):
        calls.append(kwargs["side"])
        status = "deferred_resource" if len(calls) == 2 else "completed"
        return {
            "owner": "web:alpha",
            "case": "cold",
            "side": kwargs["side"],
            "pair_index": 0,
            "status": status,
            "financial_digest": "same" if status == "completed" else "",
            "wall_sec": 1,
            "core_wall_sec": 1,
            "peak_working_set_bytes": 100,
            "peak_uss_bytes": 100,
        }

    monkeypatch.setattr(web_runner, "_run_web_sample", run)
    output = tmp_path / "paused.json"
    first = acceptance.capture_web_protocol_pair(
        output,
        protocol_path=protocol_path,
        baseline_root=baseline,
        candidate_root=candidate,
        cases=("cold", "warm"),
        paired_runs=1,
    )
    assert first["resource_paused"] is True
    assert first["status"] == "INCONCLUSIVE"
    assert calls == ["baseline", "candidate"]
    second = acceptance.capture_web_protocol_pair(
        output,
        protocol_path=protocol_path,
        baseline_root=baseline,
        candidate_root=candidate,
        cases=("cold",),
        paired_runs=1,
    )
    assert second["resource_paused"] is False
    assert calls == ["baseline", "candidate", "candidate"]
    archived = list((tmp_path / "paused_samples/resource_attempts").glob("**/sample.json"))
    assert len(archived) == 1
    assert json.loads(archived[0].read_text(encoding="utf-8"))["status"] == "deferred_resource"


def test_only_noisy_case_extends_to_seven_without_truncating_other_cases(tmp_path, monkeypatch):
    protocol_path, baseline, candidate = _protocol(tmp_path)
    calls = []

    def run(**kwargs):
        calls.append((kwargs["case"], kwargs["pair_index"], kwargs["side"]))
        return {
            "owner": "web:alpha",
            "case": kwargs["case"],
            "side": kwargs["side"],
            "pair_index": kwargs["pair_index"],
            "status": "completed",
            "financial_digest": "same",
            "wall_sec": 1,
            "core_wall_sec": 1,
            "peak_working_set_bytes": 100,
            "peak_uss_bytes": 100,
        }

    monkeypatch.setattr(web_runner, "_run_web_sample", run)
    output = tmp_path / "mixed.json"
    args = dict(
        protocol_path=protocol_path,
        baseline_root=baseline,
        candidate_root=candidate,
        cases=("cold", "warm"),
        paired_runs=3,
    )
    first = acceptance.capture_web_protocol_pair(output, **args)
    second = acceptance.capture_web_protocol_pair(output, extended_cases=("web:alpha:cold",), **args)
    assert second["status"] == "PASS"
    assert len(calls) == 20

    for side in ("baseline", "candidate"):
        assert second[side]["workload"]["paired_runs_by_case"]["web:alpha"] == {"cold": 7, "warm": 3}
        for case in ("cold", "warm"):
            assert (
                second[side]["owners"]["web:alpha"]["cases"][case]["raw_samples"][:3]
                == first[side]["owners"]["web:alpha"]["cases"][case]["raw_samples"]
            )
    # A later resume cannot silently shrink an already extended case.
    first["baseline"]["workload"]["paired_runs_by_case"]["web:alpha"]["cold"] = 3
    output.write_text(json.dumps(first), encoding="utf-8")
    acceptance.capture_web_protocol_pair(output, **args)
    assert len(calls) == 20


def test_resume_recovers_completed_atomic_sample_and_rejects_wrong_slot(tmp_path, monkeypatch):
    protocol_path, baseline, candidate = _protocol(tmp_path)
    calls = []

    def run(**kwargs):
        calls.append(kwargs["side"])
        return {
            "owner": "web:alpha",
            "case": "cold",
            "side": kwargs["side"],
            "pair_index": 0,
            "status": "completed",
            "financial_digest": "same",
            "wall_sec": 1,
            "core_wall_sec": 1,
            "peak_working_set_bytes": 100,
            "peak_uss_bytes": 100,
        }

    monkeypatch.setattr(web_runner, "_run_web_sample", run)
    output = tmp_path / "atomic.json"
    args = dict(
        protocol_path=protocol_path, baseline_root=baseline, candidate_root=candidate, cases=("cold",), paired_runs=1
    )
    acceptance.capture_web_protocol_pair(output, **args)
    sample = tmp_path / "atomic_samples/cold/alpha/pair_000/baseline/sample.json"
    pending = sample.with_name("sample.json.tmp")
    sample.replace(pending)
    acceptance.capture_web_protocol_pair(output, **args)
    assert calls == ["baseline", "candidate"] and sample.exists() and not pending.exists()
    data = json.loads(sample.read_text(encoding="utf-8"))
    data["side"] = "candidate"
    sample.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="identity does not match"):
        acceptance.capture_web_protocol_pair(output, **args)


@pytest.mark.parametrize("metric", ["core_wall_sec", "wall_sec", "peak_working_set_bytes", "peak_uss_bytes"])
def test_zero_measurements_cannot_establish_performance_acceptance(tmp_path, monkeypatch, metric):
    protocol_path, baseline, candidate = _protocol(tmp_path)

    def run(**kwargs):
        sample = {
            "owner": "web:alpha",
            "case": "cold",
            "side": kwargs["side"],
            "pair_index": 0,
            "status": "completed",
            "financial_digest": "same",
            "wall_sec": 1,
            "core_wall_sec": 1,
            "peak_working_set_bytes": 100,
            "peak_uss_bytes": 100,
        }
        sample[metric] = 0
        return sample

    monkeypatch.setattr(web_runner, "_run_web_sample", run)
    report = acceptance.capture_web_protocol_pair(
        tmp_path / "zero.json",
        protocol_path=protocol_path,
        baseline_root=baseline,
        candidate_root=candidate,
        cases=("cold",),
        paired_runs=1,
    )
    assert report["status"] == "INCONCLUSIVE"


def test_protocol_builder_covers_the_current_29_owners_and_rejects_missing_oracles(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from tools import build_web27_protocol as builder

    names = [f"owner_{i:02}" for i in range(29)]
    candidate, baseline, freeze = tmp_path / "candidate", tmp_path / "baseline", tmp_path / "freeze"
    freeze.mkdir()
    for label in ("baseline", "candidate"):
        (freeze / (label + "_source_manifest.json")).write_text('{"files": []}', encoding="utf-8")
    for name in names:
        directory = candidate / "web/strategy_library" / name
        directory.mkdir(parents=True)
        (directory / "config.ini").write_text("[strategy]\nmodule=strategy.py\n", encoding="utf-8")
    inventory = {
        "owners": [
            {"kind": "web", "semantic_id": "web:" + name, "required_index_codes": ["399006.SZ"]} for name in names
        ]
    }
    verification = {
        key: "frozen"
        for key in ("source_manifest", "source_manifest_sha256", "source_archive", "source_archive_sha256")
    }
    monkeypatch.setattr(
        builder,
        "_validate_frozen_evidence",
        lambda root: (
            {"packages": []},
            inventory,
            {
                "baseline_root": baseline,
                "pending_inputs": [],
                "inputs": [{"role": "index:399006.SZ"}],
                "verification": verification,
            },
        ),
    )
    monkeypatch.setattr("config.get_config", lambda **kwargs: SimpleNamespace())
    monkeypatch.setattr(
        "tools.strategy_backtest_smoke.discover_web_strategy_targets",
        lambda root: [SimpleNamespace(name="web:" + name) for name in names],
    )
    monkeypatch.setattr(
        builder, "_owner_record", lambda **kwargs: {"id": "web:" + kwargs["owner_name"], "name": kwargs["owner_name"]}
    )
    protocol = builder.build_protocol(freeze_root=freeze, candidate_root=candidate, output_dir=tmp_path / "protocol")
    assert len(protocol["owners"]) == 29
    assert protocol["acceptance"]["required_paired_runs"] == 3
    assert protocol["acceptance"]["required_cases"] == ["cold", "warm"]
    inventory["owners"].pop()
    with pytest.raises(ValueError, match="owner IDs differ"):
        builder.build_protocol(freeze_root=freeze, candidate_root=candidate, output_dir=tmp_path / "protocol")


def test_web_protocol_pair_interleaves_sides_and_financial_only_keeps_raw_samples(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    protocol_path, baseline_root, candidate_root = _protocol(tmp_path)
    calls: list[tuple[str, str, int]] = []

    def fake_run_web_sample(**kwargs):
        side = str(kwargs["side"])
        case = str(kwargs["case"])
        pair_index = int(kwargs["pair_index"])
        calls.append((side, case, pair_index))
        return {
            "status": "completed",
            "owner": "web:alpha",
            "case": case,
            "side": side,
            "pair_index": pair_index,
            "financial_digest": "same-digest",
            "financial_payload_path": "",
            "wall_sec": 1.0,
            "core_wall_sec": 0.5,
            "peak_rss_bytes": 10,
            "peak_working_set_bytes": 10,
            "peak_uss_bytes": 10,
            "minimum_available_bytes": 10,
        }

    monkeypatch.setattr(web_runner, "_run_web_sample", fake_run_web_sample)
    output = tmp_path / "web27.json"
    report = acceptance.capture_web_protocol_pair(
        output,
        protocol_path=protocol_path,
        baseline_root=baseline_root,
        candidate_root=candidate_root,
        cases=("cold", "warm"),
        paired_runs=3,
        financial_only=True,
    )

    assert report["status"] == "PASS"
    assert report["comparison"]["financial_exact"] is True
    assert calls == [
        ("baseline", "cold", 0),
        ("candidate", "cold", 0),
        ("candidate", "warm", 0),
        ("baseline", "warm", 0),
    ]
    raw = report["baseline"]["owners"]["web:alpha"]["cases"]["cold"]["raw_samples"]
    assert raw[0]["side"] == "baseline"
    assert report["baseline"]["workload"]["financial_only"] is True
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "PASS"


def test_web_worker_receives_absolute_spec_path_for_frozen_baseline_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    spec_path = tmp_path / "nested" / "worker_spec.json"
    spec_path.parent.mkdir()
    spec_path.write_text("{}", encoding="utf-8")
    commands: list[list[str]] = []

    class _FakeProcess:
        pid = 999999
        stdout = io.StringIO("")
        stderr = io.StringIO("")

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        commands.append(command)
        return _FakeProcess()

    monkeypatch.setattr(web_runner.subprocess, "Popen", fake_popen)
    web_runner._start_web_worker(
        source_root=tmp_path / "baseline_source",
        spec_path=spec_path,
        stdout_path=tmp_path / "stdout.log",
        stderr_path=tmp_path / "stderr.log",
    )

    assert commands
    assert Path(commands[0][-1]) == spec_path.resolve()
    assert Path(commands[0][-1]).is_absolute()


def test_web_worker_script_enables_isolated_staged_source_loading() -> None:
    assert '"ALLOW_UNSAFE_STRATEGY_PATH": "1"' in web_runner._WEB_WORKER_SCRIPT
    assert "session-owned directory contract" in web_runner._WEB_WORKER_SCRIPT
    assert "stage_timings_sec" in web_runner._WEB_WORKER_SCRIPT


def test_web_report_keeps_existing_stage_timings_with_raw_samples() -> None:
    report = {
        "owners": {
            "web:alpha": {
                "cases": {
                    "warm": {
                        "samples": [
                            {
                                "status": "completed",
                                "financial_digest": "digest-a",
                                "core_wall_sec": 2.0,
                                "stage_timings_sec": {"engine_run": 0.5, "panel_load": 1.0},
                            },
                            {
                                "status": "completed",
                                "financial_digest": "digest-a",
                                "core_wall_sec": 3.0,
                                "stage_timings_sec": {"engine_run": 0.75, "panel_load": 1.25},
                            },
                        ]
                    }
                }
            }
        }
    }

    _finalize_web_side_report(report, financial_only=False)

    performance = report["owners"]["web:alpha"]["cases"]["warm"]["performance"]
    assert performance["backtest_wall_sec_samples"] == [2.0, 3.0]
    assert performance["stage_timings_sec_samples"] == {"engine_run": [0.5, 0.75], "panel_load": [1.0, 1.25]}


def test_stage_aggregation_preserves_missing_pair_positions() -> None:
    report = {
        "owners": {
            "web:alpha": {
                "cases": {
                    "warm": {
                        "samples": [
                            {"status": "completed", "financial_digest": "a", "stage_timings_sec": {"engine_run": 1.0}},
                            {"status": "completed", "financial_digest": "a", "stage_timings_sec": {"web_export": 2.0}},
                            {"status": "completed", "financial_digest": "a", "stage_timings_sec": {"engine_run": True}},
                        ]
                    }
                }
            }
        }
    }
    _finalize_web_side_report(report, financial_only=False)
    stages = report["owners"]["web:alpha"]["cases"]["warm"]["performance"]["stage_timings_sec_samples"]
    assert stages == {"engine_run": [1.0, None, None], "web_export": [None, 2.0, None]}


@pytest.mark.parametrize("attempt_network", [False, True])
@pytest.mark.parametrize("deployment_trusted", [False, True])
@pytest.mark.parametrize("final_return_only", [False, True])
@pytest.mark.parametrize("grouped_modules", [False, True], ids=["historical", "current"])
def test_worker_measures_export_and_publication_boundaries_excluding_warmup(
    tmp_path: Path, attempt_network: bool, deployment_trusted: bool, final_return_only: bool, grouped_modules: bool
) -> None:
    source_root = tmp_path / "source"

    def source_path(current: str, historical: str) -> str:
        return current if grouped_modules else historical

    publication_path = source_path("web/library/cache_publication.py", "web/library_cache_publication.py")
    publication_module = publication_path.removesuffix(".py").replace("/", ".")
    files = {
        "app/__init__.py": "",
        "config/__init__.py": "def get_config(reload=False): return None\n",
        "app/runtime_service.py": "from types import SimpleNamespace\nclass Cache:\n    def clear(self): pass\ndef get_runtime_host():\n    return SimpleNamespace(plan_cache=Cache(), execution_cache=Cache())\n",
        "web/__init__.py": "",
        source_path(
            "web/cache/generation.py", "web/cache_generation.py"
        ): "def clear_web_cache_generations(path): pass\n",
        "tools/__init__.py": "",
        source_path(
            "tools/_support/performance/rewrite_acceptance_projection.py",
            "tools/_support/rewrite_acceptance_projection.py",
        ): f"""def financial_digest_from_result(result):
    import time
    import {publication_module} as library_cache_publication
    assert library_cache_publication.calls == 2
    for _ in range(100):
        time.perf_counter()
    return 'digest', {{}}
""",
        source_path("web/library/cache.py", "web/library_cache.py"): "",
        source_path("web/domains/library/catalog.py", "web/library_catalog.py"): "",
        source_path(
            "web/library/metadata.py", "web/library_metadata.py"
        ): "def _parse_strategy_config(path): return {}\n",
        source_path(
            "web/runs/config.py", "web/run_config.py"
        ): "def build_library_run_overrides(config, **kwargs): return {}\n",
        publication_path: "calls = 0\ndef _publish_cache(*args):\n    global calls\n    calls += 1\n",
        "web/exporter.py": "",
        source_path("web/strategies/execution_trust.py", "web/strategy_execution_trust.py"): (
            Path(__file__).resolve().parents[2] / "web/strategies/execution_trust.py"
        ).read_text(encoding="utf-8"),
        "strategies/__init__.py": "",
        "strategies/isolation/__init__.py": "",
        "strategies/isolation/adapter.py": "isolated_descriptor = None\n",
        "strategies/isolation/client.py": (
            "DockerStrategySession = SandboxLimits = None\nclass IsolationExecutionError(Exception): pass\n"
        ),
        "web/strategy_library/alpha/strategy.py": "raise AssertionError('admission must not execute source')\n",
        "web/execution.py": """from types import SimpleNamespace
def export_run():
    pass
def execute_web_backtest(*args, **kwargs):
    import os, socket
    if os.environ.get('ACCEPTANCE_TEST_NETWORK') == '1':
        try:
            socket.create_connection(('example.invalid', 80))
        except RuntimeError:
            pass
    export_run()
    return SimpleNamespace(status='completed', error=None, run_result=SimpleNamespace(timings_sec={'engine_run': 0.5},payload=SimpleNamespace(metrics=SimpleNamespace(final_net_value=1.5),engine_id='legacy')))
""",
        source_path("web/library/runtime.py", "web/library_runtime.py"): f"""import itertools
import os
import time
from web.execution import execute_web_backtest
import {publication_module} as library_cache_publication
time.perf_counter = itertools.count().__next__
def _run_single(*args, **kwargs):
    assert os.environ['PROFILE_TIMING'] == '1'
    execute_web_backtest()
    library_cache_publication._publish_cache()
    return {{'status': 'completed'}}
""",
    }
    for relative, source in files.items():
        path = source_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    original_source = source_root / "web/strategy_library/alpha/strategy.py"
    staged_source = tmp_path / "stage/web/strategy_library/alpha/strategy.py"
    staged_source.parent.mkdir(parents=True)
    staged_source.write_bytes(original_source.read_bytes())
    deployment = source_root / "config/strategy-deployment.json"
    deployment.parent.mkdir(exist_ok=True)
    deployment.write_text(
        json.dumps(
            {
                "version": 1,
                "trusted_sources": [
                    {
                        "path": str(original_source),
                        "sha256": hashlib.sha256(original_source.read_bytes()).hexdigest()
                        if deployment_trusted
                        else "0" * 64,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    capture_path = tmp_path / "capture.json"
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(
        json.dumps(
            {
                "source_root": str(source_root),
                "stage_root": str(tmp_path / "stage"),
                "data_root": str(tmp_path / "data"),
                "price_panel": str(tmp_path / "panel.parquet"),
                "capture_path": str(capture_path),
                "payload_path": str(tmp_path / "payload.json"),
                "owner_name": "alpha",
                "original_source_path": str(original_source),
                "window": {},
                "warmup": True,
                "final_return_only": final_return_only,
            }
        ),
        encoding="utf-8",
    )
    process = subprocess.run(
        [sys.executable, "-c", web_runner._WEB_WORKER_SCRIPT, str(spec_path)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=20,
        env={**os.environ, "ACCEPTANCE_TEST_NETWORK": "1" if attempt_network else "0"},
    )
    sample = json.loads(capture_path.read_text(encoding="utf-8"))
    if not deployment_trusted:
        assert process.returncode != 0
        assert sample["status"] == "failed"
        assert "not registered in the selected deployment" in sample["error"]
        return
    if final_return_only:
        if attempt_network:
            assert process.returncode != 0 and sample["status"] == "failed"
            assert "network fallback" in sample["error"]
        else:
            assert process.returncode == 0, process.stderr
            assert sample["final_cumulative_return"] == 0.5
            assert sample["performance_evaluated"] is False
            assert sample["scope"] == "final_cumulative_return_only"
            assert not (tmp_path / "payload.json").exists()
        return
    assert process.returncode == 0, process.stderr
    admitted = json.loads((tmp_path / "stage/deployment.json").read_text(encoding="utf-8"))
    assert admitted["trusted_sources"] == [
        {"path": str(staged_source), "sha256": hashlib.sha256(staged_source.read_bytes()).hexdigest()}
    ]
    assert sample["source_identity"]["import_isolation_ok"], sample["source_identity"]["foreign_product_imports"]
    assert sample["status"] == ("failed" if attempt_network else "completed"), sample
    assert bool(sample["network_fallback_attempts"]) is attempt_network
    assert sample["core_wall_sec"] == 7.0
    assert sample["stage_timings_sec"] == {
        "engine_run": 0.5,
        "web_export": 1.0,
        "web_execution": 3.0,
        "library_publication": 1.0,
    }
    assert sample["source_identity"]["import_isolation_ok"] is True


def test_frozen_indices_are_verified_in_the_bound_stock_data_root(tmp_path: Path) -> None:
    from tools._support.performance.rewrite_acceptance_capture_web_protocol import _protocol_data_paths

    protocol_path, _, candidate_root = _protocol(tmp_path)
    protocol = load_web_protocol(protocol_path)
    data_root = Path(protocol["inputs"]["files"][0]["frozen_path"]).parent
    index = data_root / "prices" / "399006.SZ.csv"
    index.parent.mkdir()
    index.write_text("trade_date,close\n20240101,1000\n", encoding="utf-8")
    protocol["additional_frozen_indices"] = [
        {"code": "399006.SZ", "path": str(index), "sha256": hashlib.sha256(index.read_bytes()).hexdigest()}
    ]
    paths = _protocol_data_paths(protocol, protocol_path, candidate_root)
    assert paths["index:399006.SZ"] == index.resolve()
    index.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="index hash mismatch"):
        _protocol_data_paths(protocol, protocol_path, candidate_root)
    protocol["additional_frozen_indices"][0]["path"] = str(tmp_path / "escaped.csv")
    with pytest.raises(ValueError, match="outside the bound data root"):
        _protocol_data_paths(protocol, protocol_path, candidate_root)


def test_resource_observer_freezes_product_peaks_before_oracle(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from types import SimpleNamespace

    marker = tmp_path / "finished.json"
    marker.write_text(json.dumps({"finished_at": 11.0}), encoding="utf-8")
    states = iter([None, None, 0, 0])
    process = SimpleNamespace(poll=lambda: next(states))
    peaks_observed = []

    def peaks(*args):
        peaks_observed.append(True)
        return (10, 20, 30)

    monkeypatch.setattr(web_runner, "_update_worker_peaks", peaks)
    monkeypatch.setattr(web_runner.time, "perf_counter", lambda: 11.0)
    thread = SimpleNamespace(join=lambda **kwargs: None)
    result = web_runner._monitor_web_worker(
        process=process,
        root_process=object(),
        known_processes={},
        resource_state=web_runner._WebResourceState(None, 0, 100, 0, 0),
        started=10.0,
        stdout_thread=thread,
        stderr_thread=thread,
        errors=[],
        measurement_path=marker,
    )
    assert len(peaks_observed) == 1
    assert marker.with_suffix(".ack").exists()
    assert result["wall_sec"] == 1.0
    assert result["peak_uss_bytes"] == 30


@pytest.mark.parametrize("available", [0, 1024])
def test_unavailable_or_insufficient_resource_measurement_never_admits_a_sample(available: int) -> None:
    sample = web_runner._deferred_start_sample(
        state=web_runner._WebResourceState(None, available, 60, 2048, 1024),
        owner_id="web:alpha",
        case="cold",
        side="baseline",
        pair_index=0,
        source_identity={},
        started=web_runner.time.perf_counter(),
    )
    assert sample["status"] == "deferred_resource"
    assert sample["minimum_available_bytes"] == available


def test_capture_owner_report_runs_real_offline_owner_and_publishes_full_artifacts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import backtest.artifacts.runtime as artifact_runtime
    import backtest.orchestration as orchestration
    import tools.strategy_backtest_smoke as smoke
    from backtest.artifacts import resolve_current_generation
    from backtest.context import RunControl
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    module = "strategy_library.builtin.offline_smoke"
    target = smoke.StrategyTarget(
        module, "strategy_library", module, str(smoke.ROOT / "strategy_library/builtin/offline_smoke.py")
    )
    monkeypatch.setattr(smoke, "discover_strategy_library_targets", lambda _dirs: [target])
    actual_run = orchestration.run_prepared_backtest
    actual_project = artifact_runtime.project_run_result_artifacts
    observed = {}
    calls = []

    def run(prepared, *, control):
        assert prepared.artifact_policy.value == "full"
        assert isinstance(control, RunControl)
        observed["control"] = control
        calls.append("run")
        return actual_run(prepared, control=control)

    def project(**kwargs):
        assert kwargs["control"] is observed["control"]
        assert kwargs["defer_publish"] is False
        calls.append("project")
        result = actual_project(**kwargs)
        output_root = Path(kwargs["cfg"].paths.signal_data).parent
        generation = resolve_current_generation(output_root)
        assert generation is not None
        entries = generation.manifest["artifacts"]
        assert entries
        assert all(generation.artifact_path(entry["relative_path"]).is_file() for entry in entries)
        assert (Path(kwargs["cfg"].paths.signal_data) / "strategy_spec.json").is_file()
        observed["digest"], observed["payload"] = financial_digest_from_result(result)
        return result

    monkeypatch.setattr(orchestration, "run_prepared_backtest", run)
    monkeypatch.setattr(artifact_runtime, "project_run_result_artifacts", project)
    output = tmp_path / "owner_capture.json"
    report = acceptance.capture_owner_report(output, include_web=False)

    assert calls == ["run", "project"]
    assert report["status"] == "captured"
    assert report["summary"] == {"total": 1, "completed": 1, "no_signal": 0, "failed": 0}
    assert report["workload"]["artifact_policy"] == "full"
    assert report["identity"]["dataset"] == "tools.strategy_backtest_smoke.deterministic_fixture"
    owner = report["owners"][module]
    assert owner["mode"] == "panel"
    assert owner["financial_digest"] == observed["digest"]
    assert len(owner["financial_digest"]) == 64
    assert owner["financial_payload"] == observed["payload"]
    assert owner["digest_stable"] is True
    assert json.loads(output.read_text(encoding="utf-8")) == report


def test_measurement_snapshot_freezes_the_moved_observer(tmp_path, monkeypatch):
    from tools import build_web27_protocol as builder

    observer = tmp_path / "tools/_support/performance/rewrite_acceptance_capture_web_worker.py"
    observer.parent.mkdir(parents=True)
    observer.write_bytes(b"revision = 1")
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    snapshot = builder._measurement_identity(tmp_path / "capture")
    assert {
        "path": observer.relative_to(tmp_path).as_posix(),
        "sha256": hashlib.sha256(observer.read_bytes()).hexdigest(),
    } in snapshot["files"]
