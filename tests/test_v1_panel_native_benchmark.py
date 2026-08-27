from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tools import benchmark_v1_panel_native as benchmark
from tools import benchmark_v1_panel_native_reports as report_builders
from tools import benchmark_v1_input_contracts as input_contracts
from tools import benchmark_v1_input_freeze as input_freeze
from core.panel_identity import (
    canonical_manifest_hash,
    dataset_id_for_manifest,
    semantic_fingerprint,
    source_config_hash,
)


pytestmark = pytest.mark.unit


def _nan_with_payload(bits: int) -> float:
    return np.asarray([bits], dtype=np.uint64).view(np.float64)[0]


def test_digest_normalizes_nan_payload_and_preserves_finite_bits(tmp_path: Path) -> None:
    left = pd.DataFrame(
        {
            "value": np.asarray([1.0, _nan_with_payload(0x7FF8000000000001)]),
            "flag": np.asarray([True, False]),
        }
    )
    right = pd.DataFrame(
        {
            "value": np.asarray([1.0, _nan_with_payload(0x7FF80000000000FF)]),
            "flag": np.asarray([True, False]),
        }
    )

    baseline = benchmark.write_financial_snapshot({"equity": left}, tmp_path / "baseline")
    candidate = benchmark.write_financial_snapshot({"equity": right}, tmp_path / "candidate")

    assert baseline["digest"] == candidate["digest"]
    comparison = benchmark.compare_financial_snapshots(
        tmp_path / "baseline" / "manifest.json",
        tmp_path / "candidate" / "manifest.json",
    )
    assert comparison["equal"] is True
    assert comparison["first_difference"] is None


def test_digest_reports_first_stage_column_and_row_difference(tmp_path: Path) -> None:
    left = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "net_value": [1.0, 1.25],
        }
    )
    right = left.copy()
    right.loc[1, "net_value"] = np.nextafter(np.float64(1.25), np.float64(2.0))
    benchmark.write_financial_snapshot({"equity": left}, tmp_path / "baseline")
    benchmark.write_financial_snapshot({"equity": right}, tmp_path / "candidate")

    comparison = benchmark.compare_financial_snapshots(
        tmp_path / "baseline" / "manifest.json",
        tmp_path / "candidate" / "manifest.json",
    )

    assert comparison["equal"] is False
    assert comparison["first_difference"] == {
        "stage": "equity",
        "column": "net_value",
        "column_index": 2,
        "row": 1,
        "kind": "value",
        "baseline": 1.25,
        "candidate": np.nextafter(np.float64(1.25), np.float64(2.0)),
    }


def test_digest_header_captures_column_order_and_logical_dtype(tmp_path: Path) -> None:
    left = pd.DataFrame({"qty": np.asarray([1, 2], dtype=np.int32), "score": [1.0, 2.0]})
    right = left.loc[:, ["score", "qty"]].copy()
    benchmark.write_financial_snapshot({"fills": left}, tmp_path / "baseline")
    benchmark.write_financial_snapshot({"fills": right}, tmp_path / "candidate")

    comparison = benchmark.compare_financial_snapshots(
        tmp_path / "baseline" / "manifest.json",
        tmp_path / "candidate" / "manifest.json",
    )

    assert comparison["equal"] is False
    assert comparison["first_difference"]["kind"] == "stage_header"
    assert comparison["first_difference"]["stage"] == "fills"


def test_fixed_input_verification_fails_closed_on_panel_change(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    panel = tmp_path / "panel.parquet"
    manifest = tmp_path / "panel.manifest.json"
    panel.write_bytes(b"frozen")
    frozen_sha256 = hashlib.sha256(panel.read_bytes()).hexdigest()
    manifest_payload = {
        "format": "parquet",
        "schema_version": 3,
        "source": "fixture",
        "source_config": {"source": "fixture", "columns": ["trade_date"]},
        "file_sha256": frozen_sha256,
    }
    manifest_payload["source_config_hash"] = source_config_hash(manifest_payload)
    manifest_payload["semantic_fingerprint"] = semantic_fingerprint(manifest_payload)
    manifest_payload["dataset_id"] = dataset_id_for_manifest(manifest_payload)
    manifest_payload["canonical_manifest_sha256"] = canonical_manifest_hash(manifest_payload)
    manifest.write_text(json.dumps(manifest_payload), encoding="utf-8")
    manifest_sha256 = benchmark.sha256_file(manifest)
    spec = tmp_path / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "schema_version": input_contracts.BENCHMARK_SCHEMA_VERSION,
                "inputs": {
                    "panel": {"path": "panel.parquet", "sha256": frozen_sha256},
                    "panel_manifest": {
                        "path": "panel.manifest.json",
                        "sha256": manifest_sha256,
                        "canonical_sha256": manifest_payload["canonical_manifest_sha256"],
                        "dataset_id": manifest_payload["dataset_id"],
                        "semantic_fingerprint": manifest_payload["semantic_fingerprint"],
                        "source_config_hash": manifest_payload["source_config_hash"],
                    },
                },
                "cases": [{"id": "P0"}],
                "dependencies": {},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(input_contracts, "_verify_cases", lambda _value: [])
    monkeypatch.setattr(input_contracts, "_verify_dependencies", lambda _value: [])
    panel.write_bytes(b"changed")

    report = input_contracts.verify_inputs(spec)

    assert report["ok"] is False
    assert any("input 'panel' hash mismatch" in error for error in report["errors"])
    assert any("panel manifest content hash mismatch" in error for error in report["errors"])


def test_fixed_input_verification_requires_complete_input_contract(tmp_path: Path) -> None:
    spec = tmp_path / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "schema_version": input_contracts.BENCHMARK_SCHEMA_VERSION,
                "inputs": {"panel": {"path": "panel.parquet", "sha256": ""}},
                "cases": [],
                "dependencies": {},
            }
        ),
        encoding="utf-8",
    )

    report = input_contracts.verify_inputs(spec)

    assert report["ok"] is False
    assert any("missing required entries" in error for error in report["errors"])


def test_freeze_inputs_rejects_legacy_manifest_before_writing_inputs(tmp_path: Path) -> None:
    panel = tmp_path / "panel.parquet"
    panel.write_bytes(b"panel")
    manifest = panel.with_suffix(".manifest.json")
    manifest.write_text(
        json.dumps({"format": "parquet", "schema_version": 2, "file_sha256": hashlib.sha256(b"panel").hexdigest()}),
        encoding="utf-8",
    )
    spec = tmp_path / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "universe_count": 1,
                "inputs": {
                    "panel": {"path": "panel.parquet", "sha256": ""},
                    "panel_manifest": {"path": "panel.manifest.json", "sha256": ""},
                    "universe": {"path": "universe.txt"},
                    "trade_calendar": {"path": "calendar.parquet"},
                    "industry_board": {"path": "board.parquet"},
                },
            }
        ),
        encoding="utf-8",
    )
    compiled = tmp_path / "compiled.json"
    compiled.write_text(json.dumps({"universe": {"stock_code_list": ["AAA.SZ"]}}), encoding="utf-8")

    with pytest.raises(benchmark.BenchmarkError, match="not eligible for freeze-inputs"):
        input_contracts.freeze_inputs(
            spec,
            source_compiled_plan=compiled,
            panel_path=panel,
        )

    assert not (tmp_path / "universe.txt").exists()
    assert not (tmp_path / "calendar.parquet").exists()
    assert not (tmp_path / "board.parquet").exists()


def test_freeze_inputs_failure_does_not_publish_partial_bundle(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    panel = tmp_path / "panel.parquet"
    panel.write_bytes(b"panel")
    content_sha256 = hashlib.sha256(panel.read_bytes()).hexdigest()
    manifest_payload = {
        "format": "parquet",
        "schema_version": 3,
        "source": "fixture",
        "source_config": {"source": "fixture", "columns": ["trade_date"]},
        "file_sha256": content_sha256,
    }
    manifest_payload["source_config_hash"] = source_config_hash(manifest_payload)
    manifest_payload["semantic_fingerprint"] = semantic_fingerprint(manifest_payload)
    manifest_payload["dataset_id"] = dataset_id_for_manifest(manifest_payload)
    manifest_payload["canonical_manifest_sha256"] = canonical_manifest_hash(manifest_payload)
    manifest = panel.with_suffix(".manifest.json")
    manifest.write_text(json.dumps(manifest_payload), encoding="utf-8")

    universe = tmp_path / "universe.txt"
    calendar = tmp_path / "calendar.parquet"
    board = tmp_path / "board.parquet"
    universe.write_text("old\n", encoding="utf-8")
    calendar.write_bytes(b"old-calendar")
    board.write_bytes(b"old-board")
    spec = tmp_path / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "universe_count": 1,
                "inputs": {
                    "panel": {"path": "panel.parquet", "sha256": ""},
                    "panel_manifest": {"path": "panel.manifest.json", "sha256": ""},
                    "universe": {"path": "universe.txt"},
                    "trade_calendar": {"path": "calendar.parquet"},
                    "industry_board": {"path": "board.parquet"},
                },
            }
        ),
        encoding="utf-8",
    )
    compiled = tmp_path / "compiled.json"
    compiled.write_text(
        json.dumps({"universe": {"stock_code_list": ["AAA.SZ"]}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        input_freeze,
        "_freeze_calendar",
        lambda _panel: (_ for _ in ()).throw(RuntimeError("calendar materialization failed")),
    )

    with pytest.raises(RuntimeError, match="calendar materialization failed"):
        input_contracts.freeze_inputs(
            spec,
            source_compiled_plan=compiled,
            panel_path=panel,
        )

    assert universe.read_text(encoding="utf-8") == "old\n"
    assert calendar.read_bytes() == b"old-calendar"
    assert board.read_bytes() == b"old-board"
    assert not list(tmp_path.glob(".freeze-inputs-*"))


def test_freeze_inputs_rolls_back_after_committed_verification_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    panel = tmp_path / "panel.parquet"
    panel.write_bytes(b"panel")
    content_sha256 = hashlib.sha256(panel.read_bytes()).hexdigest()
    manifest_payload = {
        "format": "parquet",
        "schema_version": 3,
        "source": "fixture",
        "source_config": {"source": "fixture", "columns": ["trade_date"]},
        "file_sha256": content_sha256,
    }
    manifest_payload["source_config_hash"] = source_config_hash(manifest_payload)
    manifest_payload["semantic_fingerprint"] = semantic_fingerprint(manifest_payload)
    manifest_payload["dataset_id"] = dataset_id_for_manifest(manifest_payload)
    manifest_payload["canonical_manifest_sha256"] = canonical_manifest_hash(manifest_payload)
    panel.with_suffix(".manifest.json").write_text(json.dumps(manifest_payload), encoding="utf-8")

    universe = tmp_path / "universe.txt"
    calendar = tmp_path / "calendar.parquet"
    board = tmp_path / "board.parquet"
    spec = tmp_path / "spec.json"
    universe.write_text("old\n", encoding="utf-8")
    calendar.write_bytes(b"old-calendar")
    board.write_bytes(b"old-board")
    spec.write_text(
        json.dumps(
            {
                "universe_count": 1,
                "inputs": {
                    "panel": {"path": "panel.parquet", "sha256": ""},
                    "panel_manifest": {"path": "panel.manifest.json", "sha256": ""},
                    "universe": {"path": "universe.txt"},
                    "trade_calendar": {"path": "calendar.parquet"},
                    "industry_board": {"path": "board.parquet"},
                },
                "cases": [],
            }
        ),
        encoding="utf-8",
    )
    compiled = tmp_path / "compiled.json"
    compiled.write_text(
        json.dumps({"universe": {"stock_code_list": ["AAA.SZ"]}}),
        encoding="utf-8",
    )
    old_spec = spec.read_bytes()
    monkeypatch.setattr(
        input_freeze,
        "_freeze_calendar",
        lambda _panel: pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")]}),
    )
    calls = 0

    def _verify_inputs(_spec_path, *, panel_path_override=None):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"ok": True, "errors": []}
        return {"ok": False, "errors": ["injected committed verification failure"]}

    monkeypatch.setattr(input_contracts, "verify_inputs", _verify_inputs)

    with pytest.raises(benchmark.BenchmarkError, match="committed freeze verification failed"):
        input_contracts.freeze_inputs(
            spec,
            source_compiled_plan=compiled,
            panel_path=panel,
        )

    assert calls == 2
    assert universe.read_text(encoding="utf-8") == "old\n"
    assert calendar.read_bytes() == b"old-calendar"
    assert board.read_bytes() == b"old-board"
    assert spec.read_bytes() == old_spec
    assert not list(tmp_path.glob(".freeze-inputs-*"))


def test_ratio_bootstrap_is_deterministic() -> None:
    first = benchmark._ratio_stats([0.5, 0.75, 1.0])
    second = benchmark._ratio_stats([0.5, 0.75, 1.0])

    assert first == second
    assert first["count"] == 3
    assert 0.5 <= first["geometric_mean"] <= 1.0
    assert first["upper_95"] <= 1.0


def test_fixed_worker_env_forces_headless_plotly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLOTLY_RENDERER", "browser")
    monkeypatch.setenv("PLOTLY_SHOW", "1")

    env = benchmark._fixed_worker_env()

    assert env["PLOTLY_RENDERER"] == "json"
    assert env["PLOTLY_SHOW"] == "0"
    assert env["PYTHONHASHSEED"] == str(benchmark.BOOTSTRAP_SEED)


def test_worker_command_uses_cli_entrypoint() -> None:
    from tools import benchmark_v1_panel_native_worker as worker

    command = worker._worker_command(
        repo_root=Path("/tmp/candidate"),
        spec_path=Path("/tmp/spec.json"),
        case_id="P1",
        output_dir=Path("/tmp/output"),
        panel_path=Path("/tmp/panel.parquet"),
        baseline_legacy_contract=True,
    )

    assert Path(command[1]).name == "benchmark_v1_panel_native.py"
    assert command[2] == "worker"
    assert "--baseline-legacy-contract" in command


def test_formal_paired_ab_rejects_dirty_identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    identities = iter(
        [
            {"repo_root": str(tmp_path / "baseline"), "dirty": False},
            {"repo_root": str(tmp_path / "candidate"), "dirty": True},
        ]
    )
    monkeypatch.setattr(report_builders, "code_identity", lambda _root: next(identities))

    with pytest.raises(benchmark.BenchmarkError, match="requires two clean worktrees"):
        benchmark._paired_report(
            spec_path=input_contracts.DEFAULT_SPEC,
            baseline_root=tmp_path / "baseline",
            candidate_root=tmp_path / "candidate",
            panel_path=tmp_path / "panel.parquet",
            cases=[],
            warmups=3,
            pair_count=15,
            output_dir=tmp_path / "output",
        )


def test_engine_correctness_report_is_digest_only_and_separates_status_fields(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    identities = iter(
        [
            {"repo_root": str(tmp_path / "baseline"), "dirty": False},
            {"repo_root": str(tmp_path / "candidate"), "dirty": False},
        ]
    )
    calls: list[dict[str, object]] = []

    monkeypatch.setattr(report_builders, "code_identity", lambda _root: next(identities))
    monkeypatch.setattr(
        report_builders,
        "_run_worker",
        lambda **kwargs: calls.append(kwargs) or {
            "case": kwargs["case_id"],
            "digest": f"digest-{kwargs['case_id']}",
            "digest_manifest": f"{kwargs['case_id']}-{kwargs.get('baseline_legacy_contract', False)}",
        },
    )
    monkeypatch.setattr(
        report_builders,
        "compare_financial_snapshots",
        lambda _baseline, _candidate: {
            "equal": True,
            "first_difference": None,
            "baseline_digest": "same",
            "candidate_digest": "same",
        },
    )
    monkeypatch.setattr(report_builders, "sha256_file", lambda _path: "spec-sha")

    report = benchmark._correctness_report(
        spec_path=tmp_path / "spec.json",
        baseline_root=tmp_path / "baseline",
        candidate_root=tmp_path / "candidate",
        panel_path=tmp_path / "panel.parquet",
        cases=[{"id": "P4"}, {"id": "P1"}],
        output_dir=tmp_path / "output",
    )

    assert report["cases"] == ["P1", "P4"]
    assert report["correctness_equal"] is True
    assert report["performance_no_regression"] is None
    assert report["valid"] is True
    assert report["passed"] is True
    assert len(calls) == 4
    assert all(call["measure_rss"] is False for call in calls)


def test_mini_performance_report_keeps_validity_separate_from_budget_pass() -> None:
    def sample(value: float) -> dict[str, object]:
        return {
            "measurement": {
                "decision_build_sec": value,
                "engine_run_sec": value,
                "kernel_sec": value,
                "end_to_end_sec": value,
            },
            "peak_rss_bytes": value,
        }

    pairs = [
        {
            "case": case_id,
            "pair": 1,
            "baseline": sample(1.0),
            "candidate": sample(1.04),
        }
        for case_id in report_builders.ENGINE_AUDIT_CASE_IDS
    ]

    report = report_builders._mini_performance_summary(pairs)

    assert report["valid"] is True
    assert report["passed"] is False
    assert all(not check for check in report["checks"].values())
    assert all(
        summary["valid"] is True
        and summary["within_budget"] is False
        for case_summary in report["by_case"].values()
        for summary in case_summary.values()
    )
