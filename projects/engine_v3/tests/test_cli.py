from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v3.benchmarks import BenchmarkRunnerSkeleton, execute_local_benchmark_batch
from engine_v3.data import DatasetCatalog
from engine_v3.cli import main

from .test_benchmark_batch import _write_multi_workload_manifest
from .test_benchmark_compare import _alpha_template, _beta_template
from .test_benchmark_gate import _build_leaderboard, _write_baseline_report
from .test_benchmark_promotion import _build_gate_report, _build_promotion_report
from .test_benchmark_execution import _write_dataset_manifest as _write_benchmark_dataset_manifest, _write_workload_manifest
from .test_dataset_materialization import _write_logical_snapshot_manifest, _write_materialized_snapshot_manifest
from .test_research_fixture_engine import _write_dataset_manifest


def _write_template(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=True), encoding="utf-8")


def test_cli_dry_run_workload_outputs_json(capsys) -> None:
    exit_code = main(
        [
            "dry-run-workload",
            "--project-root",
            str(Path(__file__).resolve().parents[1]),
            "--workload-id",
            "w4_ai_candidate_batch_screening",
        ]
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == 0
    assert payload["workload_id"] == "w4_ai_candidate_batch_screening"
    assert payload["warnings"]


def test_cli_inspect_dataset_outputs_json(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)

    exit_code = main(
        [
            "inspect-dataset",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "fixture_panel",
        ]
    )

    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["dataset_id"] == "fixture_panel"
    assert payload["ready"] is True
    assert payload["source_type"] == "csv_fixture"


def test_cli_inspect_dataset_reports_materialized_snapshot_summary(tmp_path: Path, capsys) -> None:
    manifest_path = _write_logical_snapshot_manifest(tmp_path)
    catalog = DatasetCatalog.from_manifest_path(manifest_path)
    entry = catalog.require("logical_panel")
    inspection_before = main(
        [
            "inspect-dataset",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "logical_panel",
            "--project-root",
            str(tmp_path),
        ]
    )
    before_payload = json.loads(capsys.readouterr().out)
    assert inspection_before == 0
    assert before_payload["ready"] is False
    assert before_payload["materialized_snapshot_summary"] is None

    target_manifest_path = Path(
        before_payload["materialization_plan"]["target_manifest_path"]
    )
    _write_materialized_snapshot_manifest(target_manifest_path)

    inspection_after = main(
        [
            "inspect-dataset",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "logical_panel",
            "--project-root",
            str(tmp_path),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert inspection_after == 0
    assert payload["ready"] is True
    assert payload["materialized_snapshot_summary"]["snapshot_version"] == "2026-04-13.snapshot.v1"
    assert payload["materialized_snapshot_summary"]["partition_fields"] == ["trade_date"]
    assert payload["materialized_snapshot_summary"]["field_names"] == ["trade_date", "stock_code", "close"]


def test_cli_inspect_dataset_reports_materialized_slice_plan(tmp_path: Path, capsys) -> None:
    manifest_path = _write_logical_snapshot_manifest(tmp_path)

    bootstrap_exit_code = main(
        [
            "inspect-dataset",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "logical_panel",
            "--project-root",
            str(tmp_path),
        ]
    )
    bootstrap_payload = json.loads(capsys.readouterr().out)
    assert bootstrap_exit_code == 0

    target_manifest_path = Path(bootstrap_payload["materialization_plan"]["target_manifest_path"])
    _write_materialized_snapshot_manifest(target_manifest_path)

    exit_code = main(
        [
            "inspect-dataset",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "logical_panel",
            "--project-root",
            str(tmp_path),
            "--field",
            "close",
            "--field",
            "missing_factor",
            "--start-date",
            "20240115",
            "--end-date",
            "20241231",
            "--preferred-format",
            "arrow",
            "--preferred-format",
            "parquet",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["materialized_slice_plan"]["chosen_format"] == "arrow"
    assert payload["materialized_slice_plan"]["requested_fields"] == ["close", "missing_factor"]
    assert payload["materialized_slice_plan"]["projected_fields"] == ["close", "trade_date"]
    assert payload["materialized_slice_plan"]["missing_fields"] == ["missing_factor"]
    assert payload["materialized_slice_plan"]["window_within_snapshot"] is True


def test_cli_inspect_dataset_reports_materialized_loader_target(tmp_path: Path, capsys) -> None:
    manifest_path = _write_logical_snapshot_manifest(tmp_path)

    bootstrap_exit_code = main(
        [
            "inspect-dataset",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "logical_panel",
            "--project-root",
            str(tmp_path),
        ]
    )
    bootstrap_payload = json.loads(capsys.readouterr().out)
    assert bootstrap_exit_code == 0

    target_manifest_path = Path(bootstrap_payload["materialization_plan"]["target_manifest_path"])
    _write_materialized_snapshot_manifest(target_manifest_path)

    exit_code = main(
        [
            "inspect-dataset",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "logical_panel",
            "--project-root",
            str(tmp_path),
            "--field",
            "close",
            "--preferred-format",
            "arrow",
            "--resolve-loader-target",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["materialized_loader_target"]["chosen_format"] == "arrow"
    assert payload["materialized_loader_target"]["artifact_relative_path"] == "data/panel_snapshot.arrow"
    assert Path(payload["materialized_loader_target"]["artifact_resolved_path"]).exists()
    assert payload["materialized_loader_target"]["projected_fields"] == ["close", "trade_date"]


def test_cli_compile_template_outputs_strategy_ir(tmp_path: Path, capsys) -> None:
    template_file = tmp_path / "template.json"
    _write_template(
        template_file,
        {
            "template_id": "topn_basic",
            "template_version": "2026-04-12.v1",
            "strategy_id": "demo_cli",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5"],
            "score_expression": "ret_5",
            "top_k": 2,
        },
    )

    exit_code = main(["compile-template", "--template-file", str(template_file)])
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["strategy_id"] == "demo_cli"
    assert payload["top_k"] == 2


def test_cli_run_fixture_outputs_research_result(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    template_file = tmp_path / "template.json"
    _write_template(
        template_file,
        {
            "template_id": "topn_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "fixture_demo",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "volume_ratio", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0", "volume_ratio >= 1.0"],
            "score_expression": "0.7 * ret_5 + 0.3 * volume_ratio",
            "top_k": 2,
        },
    )

    exit_code = main(
        [
            "run-fixture",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "fixture_panel",
            "--template-file",
            str(template_file),
            "--request-id",
            "fixture_cli_req",
            "--start-date",
            "20260102",
            "--end-date",
            "20260106",
            "--benchmark-id",
            "fixture_cli_benchmark",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["status"] == "completed"
    assert payload["metrics"]["final_net_value"] == 1.082118


def test_cli_run_fixture_batch_outputs_ranked_report(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )
    _write_template(
        template_dir / "beta_top2.json",
        {
            "template_id": "top2_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "beta_top2",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "volume_ratio", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0", "volume_ratio >= 1.0"],
            "score_expression": "0.7 * ret_5 + 0.3 * volume_ratio",
            "top_k": 2,
        },
    )

    exit_code = main(
        [
            "run-fixture-batch",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "fixture_panel",
            "--template-dir",
            str(template_dir),
            "--request-id-prefix",
            "fixture_batch_cli",
            "--start-date",
            "20260102",
            "--end-date",
            "20260106",
            "--benchmark-id",
            "fixture_batch_benchmark",
            "--top-n",
            "1",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["completed_count"] == 2
    assert payload["failed_count"] == 0
    assert payload["top_results"][0]["strategy_id"] == "alpha_top1"
    assert len(payload["top_results"]) == 1
    assert payload["artifact_paths"] == {}


def test_cli_run_fixture_batch_writes_artifacts(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    template_dir = tmp_path / "templates"
    output_dir = tmp_path / "artifacts"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )

    exit_code = main(
        [
            "run-fixture-batch",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "fixture_panel",
            "--template-dir",
            str(template_dir),
            "--request-id-prefix",
            "fixture_batch_cli",
            "--start-date",
            "20260102",
            "--end-date",
            "20260106",
            "--benchmark-id",
            "fixture_batch_benchmark",
            "--top-n",
            "1",
            "--output-dir",
            str(output_dir),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert Path(payload["artifact_paths"]["batch_report_json"]).exists()
    assert Path(payload["artifact_paths"]["top_results_json"]).exists()
    assert Path(payload["artifact_paths"]["summary_md"]).exists()


def test_cli_run_fixture_batch_rejects_mixed_output_targets(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )

    with pytest.raises(ValueError, match="output-dir and output-root cannot be used together"):
        main(
            [
                "run-fixture-batch",
                "--dataset-manifest",
                str(manifest_path),
                "--dataset-id",
                "fixture_panel",
                "--template-dir",
                str(template_dir),
                "--request-id-prefix",
                "fixture_batch_cli",
                "--start-date",
                "20260102",
                "--end-date",
                "20260106",
                "--benchmark-id",
                "fixture_batch_benchmark",
                "--output-dir",
                str(tmp_path / "artifacts"),
                "--output-root",
                str(tmp_path / "local_runs"),
            ]
        )


def test_cli_run_fixture_batch_writes_run_record(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    template_dir = tmp_path / "templates"
    output_root = tmp_path / "local_runs"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )

    exit_code = main(
        [
            "run-fixture-batch",
            "--dataset-manifest",
            str(manifest_path),
            "--dataset-id",
            "fixture_panel",
            "--template-dir",
            str(template_dir),
            "--request-id-prefix",
            "fixture_batch_cli",
            "--start-date",
            "20260102",
            "--end-date",
            "20260106",
            "--benchmark-id",
            "fixture_batch_benchmark",
            "--top-n",
            "1",
            "--output-root",
            str(output_root),
            "--run-id",
            "fixture_run_001",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["run_record"]["run_id"] == "fixture_run_001"
    assert Path(payload["run_record"]["run_dir"]).exists()
    assert Path(payload["run_record"]["run_dir"]).joinpath("run_record.json").exists()


def test_cli_run_benchmark_workload_outputs_run_record(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_workload_manifest(tmp_path, ["fixture_panel"])
    template_dir = tmp_path / "templates"
    output_root = tmp_path / "local_runs"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )

    exit_code = main(
        [
            "run-benchmark-workload",
            "--workload-id",
            "fixture_local_benchmark",
            "--workload-manifest",
            str(workload_manifest),
            "--dataset-manifest",
            str(dataset_manifest),
            "--template-dir",
            str(template_dir),
            "--output-root",
            str(output_root),
            "--run-id",
            "benchmark_cli_001",
            "--top-n",
            "1",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["workload_id"] == "fixture_local_benchmark"
    assert payload["window"] == {"start_date": "20260102", "end_date": "20260106"}
    assert payload["run_record"]["run_id"] == "benchmark_cli_001"
    assert Path(payload["run_record"]["run_dir"]).joinpath("batch_report.json").exists()


def test_cli_run_benchmark_batch_outputs_batch_index(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
            {
                "id": "fixture_workload_b",
                "name": "Workload B",
                "priority": 2,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_b"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
        ],
    )
    template_dir = tmp_path / "templates"
    output_root = tmp_path / "local_batches"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-12.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )

    exit_code = main(
        [
            "run-benchmark-batch",
            "--workload-id",
            "fixture_workload_a",
            "--workload-id",
            "fixture_workload_b",
            "--workload-manifest",
            str(workload_manifest),
            "--dataset-manifest",
            str(dataset_manifest),
            "--template-dir",
            str(template_dir),
            "--output-root",
            str(output_root),
            "--batch-id",
            "benchmark_batch_cli_001",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["batch_id"] == "benchmark_batch_cli_001"
    assert payload["completed_count"] == 2
    assert payload["failed_count"] == 0
    assert Path(payload["artifact_paths"]["batch_index_json"]).exists()
    assert Path(payload["artifact_paths"]["runs_root"]).joinpath("fixture_workload_a", "run_record.json").exists()


def test_cli_compare_benchmark_batches_outputs_compare_artifacts(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            }
        ],
    )
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)
    output_root = tmp_path / "local_batches"

    base_report = execute_local_benchmark_batch(
        runner,
        ["fixture_workload_a"],
        _alpha_template(),
        output_root,
        batch_id="compare_base_batch",
        top_n=1,
    )
    target_report = execute_local_benchmark_batch(
        runner,
        ["fixture_workload_a"],
        _alpha_template(),
        output_root,
        batch_id="compare_target_batch",
        top_n=1,
    )

    exit_code = main(
        [
            "compare-benchmark-batches",
            "--base-batch",
            base_report.batch_dir,
            "--target-batch",
            target_report.batch_dir,
            "--output-dir",
            str(tmp_path / "compare_output_cli"),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["base_batch_id"] == "compare_base_batch"
    assert payload["target_batch_id"] == "compare_target_batch"
    assert Path(payload["artifact_paths"]["benchmark_compare_json"]).exists()
    assert Path(payload["artifact_paths"]["summary_md"]).exists()


def test_cli_select_benchmark_workloads_outputs_selected_ids(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
            {
                "id": "fixture_workload_b",
                "name": "Workload B",
                "priority": 3,
                "status": "fixture_ready",
                "runner_status": "manual_loop_only",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_b"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
        ],
    )

    exit_code = main(
        [
            "select-benchmark-workloads",
            "--workload-manifest",
            str(workload_manifest),
            "--dataset-manifest",
            str(dataset_manifest),
            "--runner-status",
            "available_now",
            "--max-priority",
            "2",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["selected_workload_ids"] == ["fixture_workload_a"]
    assert payload["selected_count"] == 1


def test_cli_run_benchmark_batch_supports_selection_filters(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
            {
                "id": "fixture_workload_b",
                "name": "Workload B",
                "priority": 2,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_b"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
            {
                "id": "fixture_workload_c",
                "name": "Workload C",
                "priority": 3,
                "status": "fixture_ready",
                "runner_status": "manual_loop_only",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_c"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
        ],
    )
    template_dir = tmp_path / "templates"
    output_root = tmp_path / "local_batches_selector"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-13.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )

    exit_code = main(
        [
            "run-benchmark-batch",
            "--workload-manifest",
            str(workload_manifest),
            "--dataset-manifest",
            str(dataset_manifest),
            "--template-dir",
            str(template_dir),
            "--output-root",
            str(output_root),
            "--runner-status",
            "available_now",
            "--max-priority",
            "2",
            "--batch-id",
            "benchmark_batch_selector_cli",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["requested_workload_ids"] == ["fixture_workload_a", "fixture_workload_b"]
    assert payload["completed_count"] == 2
    assert Path(payload["artifact_paths"]["runs_root"]).joinpath("fixture_workload_a", "run_record.json").exists()
    assert Path(payload["artifact_paths"]["runs_root"]).joinpath("fixture_workload_b", "run_record.json").exists()


def test_cli_run_benchmark_batch_rejects_mixed_ids_and_selection_filters(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            }
        ],
    )
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-13.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )

    with pytest.raises(ValueError, match="workload-id cannot be combined with workload selection filters"):
        main(
            [
                "run-benchmark-batch",
                "--workload-id",
                "fixture_workload_a",
                "--workload-manifest",
                str(workload_manifest),
                "--dataset-manifest",
                str(dataset_manifest),
                "--template-dir",
                str(template_dir),
                "--output-root",
                str(tmp_path / "local_batches_selector_mixed"),
                "--runner-status",
                "available_now",
            ]
        )


def test_cli_run_benchmark_batch_requires_ids_or_selection_filters(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            }
        ],
    )
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-13.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )

    with pytest.raises(ValueError, match="run-benchmark-batch requires workload-id or at least one workload selection filter"):
        main(
            [
                "run-benchmark-batch",
                "--workload-manifest",
                str(workload_manifest),
                "--dataset-manifest",
                str(dataset_manifest),
                "--template-dir",
                str(template_dir),
                "--output-root",
                str(tmp_path / "local_batches_selector_empty"),
            ]
        )


def test_cli_run_benchmark_batch_rejects_empty_selector_match(tmp_path: Path) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            }
        ],
    )
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-13.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )

    with pytest.raises(ValueError, match="no workloads matched the provided selection filters"):
        main(
            [
                "run-benchmark-batch",
                "--workload-manifest",
                str(workload_manifest),
                "--dataset-manifest",
                str(dataset_manifest),
                "--template-dir",
                str(template_dir),
                "--output-root",
                str(tmp_path / "local_batches_selector_none"),
                "--runner-status",
                "manual_loop_only",
            ]
        )


def test_cli_aggregate_benchmark_batches_outputs_leaderboard_artifacts(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
            {
                "id": "fixture_workload_b",
                "name": "Workload B",
                "priority": 2,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_b"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
        ],
    )
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)
    output_root = tmp_path / "local_batches_aggregate"

    execute_local_benchmark_batch(
        runner,
        ["fixture_workload_a"],
        _alpha_template(),
        output_root,
        batch_id="benchmark_batch_alpha_cli",
        top_n=1,
    )
    execute_local_benchmark_batch(
        runner,
        ["fixture_workload_b"],
        _beta_template(),
        output_root,
        batch_id="benchmark_batch_beta_cli",
        top_n=1,
    )

    exit_code = main(
        [
            "aggregate-benchmark-batches",
            "--batch-root",
            str(output_root),
            "--output-dir",
            str(tmp_path / "leaderboard_output_cli"),
            "--top-n",
            "1",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["batch_count"] == 2
    assert payload["leaderboard_count"] == 2
    assert payload["leaderboard"][0]["rank"] == 1
    assert Path(payload["artifact_paths"]["benchmark_leaderboard_json"]).exists()
    assert Path(payload["artifact_paths"]["leaderboard_json"]).exists()
    assert Path(payload["artifact_paths"]["summary_md"]).exists()


def test_cli_gate_benchmark_leaderboard_outputs_gate_artifacts(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
            {
                "id": "fixture_workload_b",
                "name": "Workload B",
                "priority": 2,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_b"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
        ],
    )
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)
    output_root = tmp_path / "local_batches_gate"

    execute_local_benchmark_batch(
        runner,
        ["fixture_workload_a"],
        _alpha_template(),
        output_root,
        batch_id="benchmark_batch_alpha_gate",
        top_n=1,
    )
    execute_local_benchmark_batch(
        runner,
        ["fixture_workload_b"],
        _beta_template(),
        output_root,
        batch_id="benchmark_batch_beta_gate",
        top_n=1,
    )

    leaderboard_exit_code = main(
        [
            "aggregate-benchmark-batches",
            "--batch-root",
            str(output_root),
            "--output-dir",
            str(tmp_path / "leaderboard_output_gate_cli"),
            "--top-n",
            "2",
        ]
    )
    leaderboard_payload = json.loads(capsys.readouterr().out)
    baseline_report = _write_baseline_report(
        tmp_path,
        [
            {
                "workload_id": "fixture_workload_a",
                "status": "completed",
                "result": {"final_net_value": 0.5},
            }
        ],
    )

    exit_code = main(
        [
            "gate-benchmark-leaderboard",
            "--leaderboard",
            str(leaderboard_payload["artifact_paths"]["benchmark_leaderboard_json"]),
            "--baseline-report",
            str(baseline_report),
            "--output-dir",
            str(tmp_path / "gate_output_cli"),
            "--min-final-net-value",
            "0.5",
            "--min-delta-vs-baseline",
            "0.0",
            "--max-warning-count",
            "0",
            "--max-failed-template-count",
            "0",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert leaderboard_exit_code == 0
    assert exit_code == 0
    assert payload["total_count"] == 2
    assert payload["passed_count"] == 1
    assert payload["no_baseline_match_count"] == 1
    assert Path(payload["artifact_paths"]["benchmark_gate_json"]).exists()
    assert Path(payload["artifact_paths"]["summary_md"]).exists()


def test_cli_gate_benchmark_leaderboard_supports_batch_id_filter(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
            {
                "id": "fixture_workload_b",
                "name": "Workload B",
                "priority": 2,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_b"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
        ],
    )
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)
    output_root = tmp_path / "local_batches_gate_scope"

    execute_local_benchmark_batch(
        runner,
        ["fixture_workload_a"],
        _alpha_template(),
        output_root,
        batch_id="benchmark_batch_alpha_scope",
        top_n=1,
    )
    execute_local_benchmark_batch(
        runner,
        ["fixture_workload_b"],
        _beta_template(),
        output_root,
        batch_id="benchmark_batch_beta_scope",
        top_n=1,
    )

    aggregate_exit_code = main(
        [
            "aggregate-benchmark-batches",
            "--batch-root",
            str(output_root),
            "--output-dir",
            str(tmp_path / "leaderboard_output_gate_scope"),
            "--top-n",
            "2",
        ]
    )
    aggregate_payload = json.loads(capsys.readouterr().out)

    gate_exit_code = main(
        [
            "gate-benchmark-leaderboard",
            "--leaderboard",
            str(aggregate_payload["artifact_paths"]["benchmark_leaderboard_json"]),
            "--output-dir",
            str(tmp_path / "gate_output_scope_cli"),
            "--batch-id",
            "benchmark_batch_beta_scope",
            "--min-final-net-value",
            "0.0",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert aggregate_exit_code == 0
    assert gate_exit_code == 0
    assert payload["selected_batch_ids"] == ["benchmark_batch_beta_scope"]
    assert payload["total_count"] == 1
    assert payload["items"][0]["batch_id"] == "benchmark_batch_beta_scope"


def test_cli_export_promotion_candidates_outputs_artifacts(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    dataset_manifest = _write_benchmark_dataset_manifest(
        tmp_path,
        [
            {
                "id": "fixture_panel",
                "name": "Research fixture panel",
                "status": "available_fixture",
                "source_type": "csv_fixture",
                "path": str(fixture_path),
            }
        ],
    )
    workload_manifest = _write_multi_workload_manifest(
        tmp_path,
        [
            {
                "id": "fixture_workload_a",
                "name": "Workload A",
                "priority": 1,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_a"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
            {
                "id": "fixture_workload_b",
                "name": "Workload B",
                "priority": 2,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_b"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
            {
                "id": "fixture_workload_c",
                "name": "Workload C",
                "priority": 3,
                "status": "fixture_ready",
                "runner_status": "available_now",
                "dataset_refs": ["fixture_panel"],
                "repro_commands": ["python -m engine_v3.cli run-benchmark-workload --workload-id fixture_workload_c"],
                "window": {"start_time": "20260102", "end_time": "20260106"},
            },
        ],
    )
    catalog = DatasetCatalog.from_manifest_path(dataset_manifest)
    runner = BenchmarkRunnerSkeleton.from_manifest_path(workload_manifest, dataset_catalog=catalog)
    output_root = tmp_path / "local_batches_candidates"

    execute_local_benchmark_batch(
        runner,
        ["fixture_workload_a"],
        _alpha_template(),
        output_root,
        batch_id="benchmark_batch_alpha_candidates",
        top_n=1,
    )
    execute_local_benchmark_batch(
        runner,
        ["fixture_workload_b"],
        _beta_template(),
        output_root,
        batch_id="benchmark_batch_beta_candidates",
        top_n=1,
    )
    execute_local_benchmark_batch(
        runner,
        ["fixture_workload_c"],
        _alpha_template(),
        output_root,
        batch_id="benchmark_batch_gamma_candidates",
        top_n=1,
    )

    aggregate_exit_code = main(
        [
            "aggregate-benchmark-batches",
            "--batch-root",
            str(output_root),
            "--output-dir",
            str(tmp_path / "leaderboard_output_candidates"),
            "--top-n",
            "3",
        ]
    )
    aggregate_payload = json.loads(capsys.readouterr().out)

    baseline_report = _write_baseline_report(
        tmp_path,
        [
            {
                "workload_id": "fixture_workload_a",
                "status": "completed",
                "result": {"final_net_value": 0.5},
            },
            {
                "workload_id": "fixture_workload_c",
                "status": "completed",
                "result": {"final_net_value": 0.5},
            },
        ],
    )

    gate_exit_code = main(
        [
            "gate-benchmark-leaderboard",
            "--leaderboard",
            str(aggregate_payload["artifact_paths"]["benchmark_leaderboard_json"]),
            "--baseline-report",
            str(baseline_report),
            "--output-dir",
            str(tmp_path / "gate_output_candidates"),
            "--min-final-net-value",
            "0.5",
            "--min-delta-vs-baseline",
            "0.0",
            "--max-warning-count",
            "0",
            "--max-failed-template-count",
            "0",
        ]
    )
    gate_payload = json.loads(capsys.readouterr().out)

    export_exit_code = main(
        [
            "export-promotion-candidates",
            "--gate",
            str(gate_payload["artifact_paths"]["benchmark_gate_json"]),
            "--output-dir",
            str(tmp_path / "promotion_output_cli"),
            "--top-n",
            "1",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert aggregate_exit_code == 0
    assert gate_exit_code == 0
    assert export_exit_code == 0
    assert payload["total_passed_in_gate"] == 2
    assert payload["candidate_count"] == 1
    assert Path(payload["artifact_paths"]["promotion_candidates_json"]).exists()
    assert Path(payload["artifact_paths"]["summary_md"]).exists()


def test_cli_gate_benchmark_leaderboard_supports_rules_file_and_cli_override(tmp_path: Path, capsys) -> None:
    leaderboard = _build_leaderboard(tmp_path)
    baseline_report = _write_baseline_report(
        tmp_path,
        [
            {
                "workload_id": "fixture_workload_a",
                "status": "completed",
                "result": {"final_net_value": 0.5},
            },
            {
                "workload_id": "fixture_workload_c",
                "status": "completed",
                "result": {"final_net_value": 0.5},
            },
        ],
    )
    rules_file = tmp_path / "gate_rules.json"
    rules_file.write_text(
        json.dumps(
            {
                "baseline_report": str(baseline_report),
                "min_final_net_value": 0.5,
                "max_warning_count": 0,
                "max_failed_template_count": 0,
                "min_delta_vs_baseline": 0.0,
                "batch_ids": ["benchmark_batch_gamma"],
            },
            ensure_ascii=True,
            indent=2,
        ),
        encoding="utf-8",
    )

    exit_code = main(
        [
            "gate-benchmark-leaderboard",
            "--leaderboard",
            str(leaderboard.artifact_paths.benchmark_leaderboard_json),
            "--rules-file",
            str(rules_file),
            "--output-dir",
            str(tmp_path / "gate_output_rules_cli"),
            "--batch-id",
            "benchmark_batch_beta",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["selected_batch_ids"] == ["benchmark_batch_beta"]
    assert payload["total_count"] == 1
    assert payload["items"][0]["workload_id"] == "fixture_workload_b"


def test_cli_export_promotion_candidates_supports_rules_file_and_cli_override(tmp_path: Path, capsys) -> None:
    gate_report = _build_gate_report(tmp_path)
    rules_file = tmp_path / "promotion_rules.json"
    rules_file.write_text(
        json.dumps({"top_n": 2}, ensure_ascii=True, indent=2),
        encoding="utf-8",
    )

    exit_code = main(
        [
            "export-promotion-candidates",
            "--gate",
            str(gate_report.artifact_paths.benchmark_gate_json),
            "--rules-file",
            str(rules_file),
            "--output-dir",
            str(tmp_path / "promotion_output_rules_cli"),
            "--top-n",
            "1",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["applied_top_n"] == 1
    assert payload["candidate_count"] == 1


def test_cli_export_validation_payload_outputs_artifacts(tmp_path: Path, capsys) -> None:
    promotion_report = _build_promotion_report(tmp_path, top_n=1)

    exit_code = main(
        [
            "export-validation-payload",
            "--candidates",
            str(promotion_report.artifact_paths.promotion_candidates_json),
            "--output-dir",
            str(tmp_path / "validation_output_cli"),
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["bridge"] == "engine_v3_promotion_to_validation_placeholder"
    assert payload["candidate_count"] == 1
    assert payload["items"][0]["workload_id"] == "fixture_workload_a"
    assert Path(payload["artifact_paths"]["validation_payload_json"]).exists()
    assert Path(payload["artifact_paths"]["summary_md"]).exists()
