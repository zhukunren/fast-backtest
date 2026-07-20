from __future__ import annotations

import json
import subprocess
from pathlib import Path

import tools.paper_control_plane_benchmark as benchmark
from core.research_identity import stable_hash
from tools.paper_control_plane_benchmark import (
    GOVERNANCE_CASES,
    _deterministic_projection,
    benchmark_fault_detection,
    benchmark_governance,
    benchmark_overhead,
    benchmark_replay,
    main,
    run_benchmark,
)


def test_fault_corpus_distinguishes_syntax_baseline_from_control_plane() -> None:
    report = benchmark_fault_detection()

    assert report["case_count"] == 20
    assert report["clean_case_count"] == 3
    assert report["fault_case_count"] == 17
    assert report["baseline"]["true_positive"] == 1
    assert report["baseline"]["domain_fault_recall"] == 0.0
    assert report["proposed"]["true_positive"] == 17
    assert report["proposed"]["false_positive"] == 0
    assert report["proposed"]["domain_fault_recall"] == 1.0
    assert report["proposed"]["expected_issue_code_recall"] == 1.0


def test_fault_detection_reports_four_component_ablations_and_legacy_aliases() -> None:
    report = benchmark_fault_detection()
    ablations = report["ablations"]

    assert set(ablations) == {
        "syntax_only",
        "syntax_plus_domain",
        "syntax_plus_security",
        "full_control_plane",
    }
    assert ablations["syntax_only"]["true_positive"] == 1
    assert ablations["syntax_plus_domain"]["true_positive"] == 13
    assert ablations["syntax_plus_domain"]["domain_fault_recall"] == 0.75
    assert ablations["syntax_plus_security"]["true_positive"] == 5
    assert ablations["syntax_plus_security"]["domain_fault_recall"] == 0.25
    assert ablations["full_control_plane"]["true_positive"] == 17
    assert all(item["false_positive"] == 0 for item in ablations.values())
    assert ablations["syntax_plus_domain"]["fault_family_detection"] == {
        "syntax": {"fault_count": 1, "detected_count": 1, "recall": 1.0},
        "static_domain": {"fault_count": 12, "detected_count": 12, "recall": 1.0},
        "security": {"fault_count": 4, "detected_count": 0, "recall": 0.0},
    }
    assert ablations["syntax_plus_security"]["fault_family_detection"]["security"]["detected_count"] == 4
    assert all(item["clean_accepted_count"] == 3 for item in ablations.values())

    metric_names = ("true_positive", "false_positive", "recall", "f1", "domain_fault_recall")
    for metric in metric_names:
        assert report["baseline"][metric] == ablations["syntax_only"][metric]
        assert report["proposed"][metric] == ablations["full_control_plane"][metric]

    cases = {row["id"]: row for row in report["cases"]}
    domain_case = cases["static_future_shift"]
    security_case = cases["security_banned_import"]
    assert domain_case["syntax_plus_domain"]["detected"] is True
    assert domain_case["syntax_plus_security"]["detected"] is False
    assert security_case["syntax_plus_domain"]["detected"] is False
    assert security_case["syntax_plus_security"]["detected"] is True
    assert all(row["control_plane"] == row["full_control_plane"] for row in report["cases"])


def test_governance_fault_injection_enforces_all_preregistered_invariants(tmp_path: Path) -> None:
    report = benchmark_governance(tmp_path)

    assert report["invariant_count"] == len(GOVERNANCE_CASES) == 9
    assert report["passed_count"] == 9
    assert report["enforcement_rate"] == 1.0
    assert report["all_passed"] is True
    assert all(row["rejected_as_expected"] and row["state_preserved"] for row in report["cases"])


def test_candidate_archive_and_static_evaluation_replay_are_identical(tmp_path: Path) -> None:
    report = benchmark_replay(tmp_path, repeats=3)

    assert report["repeat_count"] == 3
    assert report["all_equal"] is True
    assert report["financial_metrics_evaluated"] is False
    assert all(report["required_equalities"].values())
    assert len({row["identity_sha256"] for row in report["replays"]}) == 1
    assert all(Path(row["archive_path"]).read_bytes() for row in report["replays"])


def test_v1_backtest_replay_binds_isolated_process_outputs(monkeypatch, tmp_path: Path) -> None:
    def fake_run(command, **_kwargs):
        json_out = Path(command[command.index("--json-out") + 1])
        output_root = Path(command[command.index("--output-root") + 1])
        sample_dir = output_root / "_work" / "offline_fixture"
        prices_dir = sample_dir / "prices"
        prices_dir.mkdir(parents=True, exist_ok=True)
        (prices_dir / "300001.SZ.csv").write_text("trade_date,close\n20250102,10\n", encoding="utf-8")
        (sample_dir / "stock_basic.csv").write_text("stock_code\n300001.SZ\n", encoding="utf-8")
        payload = {
            "ok": True,
            "sample_dir": str(sample_dir.resolve()),
            "results": [
                {
                    "status": "completed",
                    "duration_sec": 0.25,
                    "final_net_value": 1.2451471702583727,
                    "max_drawdown": 0.0875020130831232,
                    "signal_stock_count": 1,
                    "trade_count": 1,
                }
            ],
        }
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(payload), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr(benchmark.subprocess, "run", fake_run)

    report = benchmark.benchmark_v1_backtest_replay(tmp_path, repeats=10, numeric_tolerance=1e-12)

    assert report["repeat_count"] == 10
    assert report["all_equal"] is True
    assert report["financial_metrics_evaluated"] is True
    assert report["profitability_evaluated"] is False
    assert all(report["protocol_binding_checks"].values())
    assert all(report["required_equalities"].values())
    assert report["financial_metric_repeatability"]["final_net_value"]["matching_repeats"] == 10
    assert len({row["composite_identity_sha256"] for row in report["replays"]}) == 1


def test_overhead_benchmark_reports_paired_nonnegative_detector_latencies() -> None:
    report = benchmark_overhead(iterations=2)

    assert report["iterations"] == 2
    assert report["baseline"]["evaluation_count"] == 40
    assert report["proposed"]["evaluation_count"] == 40
    assert set(report["configurations"]) == {
        "syntax_only",
        "syntax_plus_domain",
        "syntax_plus_security",
        "full_control_plane",
    }
    assert all(item["evaluation_count"] == 40 for item in report["configurations"].values())
    assert set(report["paired_overhead_vs_syntax_only"]) == {
        "syntax_plus_domain",
        "syntax_plus_security",
        "full_control_plane",
    }
    assert report["baseline"]["median_ms"] >= 0.0
    assert report["proposed"]["median_ms"] >= 0.0
    assert report["hardware_normalized"] is False


def test_cli_writes_machine_readable_report(tmp_path: Path, capsys) -> None:
    output = tmp_path / "benchmark.json"
    work_dir = tmp_path / "artifacts"

    rc = main(
        [
            "--output",
            str(output),
            "--work-dir",
            str(work_dir),
            "--overhead-iterations",
            "1",
            "--replay-repeats",
            "2",
            "--v1-replay-repeats",
            "0",
        ]
    )
    summary = json.loads(capsys.readouterr().out)
    report = json.loads(output.read_text(encoding="utf-8"))

    assert rc == 0
    assert summary["governance_all_passed"] is True
    assert report["fault_detection"]["proposed"]["f1"] == 1.0
    assert report["deterministic_results_sha256"] == summary["deterministic_results_sha256"]


def test_deterministic_result_hash_excludes_paths_timestamps_and_timing_noise(tmp_path: Path) -> None:
    first = run_benchmark(
        work_dir=tmp_path / "first",
        overhead_iterations=1,
        replay_repeats=2,
        v1_replay_repeats=0,
    )
    second = run_benchmark(
        work_dir=tmp_path / "second",
        overhead_iterations=1,
        replay_repeats=2,
        v1_replay_repeats=0,
    )

    assert first["deterministic_results_sha256"] == second["deterministic_results_sha256"]

    first["fault_detection"]["ablations"]["syntax_plus_domain"]["true_positive"] += 1
    assert stable_hash(_deterministic_projection(first)) != first["deterministic_results_sha256"]
