from __future__ import annotations

import hashlib
import io
import json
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
            "files": [
                {
                    "role": role,
                    "frozen_path": str(path),
                    "sha256": digest(path),
                }
                for role, path in files.items()
            ]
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
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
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
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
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
    assert performance["stage_timings_sec_samples"] == {
        "engine_run": [0.5, 0.75],
        "panel_load": [1.0, 1.25],
    }
