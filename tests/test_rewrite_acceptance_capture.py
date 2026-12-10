from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tools import rewrite_acceptance_capture as capture
from tools import rewrite_acceptance_capture_web_runner as web_runner
from tools.rewrite_acceptance_capture_web_report import _finalize_web_side_report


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
    protocol = capture.load_web_protocol(protocol_path)

    selected = capture.select_web_protocol_owners(protocol, ["alpha"])

    assert [item["id"] for item in selected] == ["web:alpha"]
    with pytest.raises(ValueError, match="duplicate requested"):
        capture.select_web_protocol_owners(protocol, ["alpha", "web:alpha"])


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

    monkeypatch.setattr(capture, "_run_web_sample", fake_run_web_sample)
    output = tmp_path / "web27.json"
    report = capture.capture_web_protocol_pair(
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
def test_worker_measures_export_and_publication_boundaries_excluding_warmup(
    tmp_path: Path, attempt_network: bool, deployment_trusted: bool
) -> None:
    source_root = tmp_path / "source"
    files = {
        "web/__init__.py": "",
        "tools/__init__.py": "",
        "tools/rewrite_acceptance_projection.py": """def financial_digest_from_result(result):
    import time
    from web import library_cache_publication
    assert library_cache_publication.calls == 2
    for _ in range(100):
        time.perf_counter()
    return 'digest', {}
""",
        "web/library_cache.py": "",
        "web/library_catalog.py": "",
        "web/library_metadata.py": "",
        "web/library_cache_publication.py": "calls = 0\ndef _publish_cache(*args):\n    global calls\n    calls += 1\n",
        "web/exporter.py": "",
        "web/strategy_execution_trust.py": (
            Path(__file__).resolve().parents[1] / "web/strategy_execution_trust.py"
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
def execute_web_backtest():
    import os, socket
    if os.environ.get('ACCEPTANCE_TEST_NETWORK') == '1':
        try:
            socket.create_connection(('example.invalid', 80))
        except RuntimeError:
            pass
    export_run()
    return SimpleNamespace(status='completed', error=None, run_result=SimpleNamespace(timings_sec={'engine_run': 0.5}))
""",
        "web/library_runtime.py": """import itertools
import os
import time
from web.execution import execute_web_backtest
from web import library_cache_publication
time.perf_counter = itertools.count().__next__
def _run_single(*args, **kwargs):
    assert os.environ['PROFILE_TIMING'] == '1'
    execute_web_backtest()
    library_cache_publication._publish_cache()
    return {'status': 'completed'}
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
    deployment.parent.mkdir()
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
    from tools.rewrite_acceptance_capture_web_protocol import _protocol_data_paths

    protocol_path, _, candidate_root = _protocol(tmp_path)
    protocol = capture.load_web_protocol(protocol_path)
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
