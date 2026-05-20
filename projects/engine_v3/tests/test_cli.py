from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v3.cli import main

from .test_research_fixture_engine import _write_dataset_manifest


def _write_template(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=True), encoding="utf-8")


def _write_snapshot_manifest(root: Path) -> Path:
    csv_path = root / "part-000.csv"
    csv_path.write_text(
        "trade_date,stock_code,close,score\n"
        "2024-01-02,300001.SZ,10.5,0.1\n"
        "2024-01-03,300002.SZ,11.5,0.2\n",
        encoding="utf-8",
    )
    manifest_path = root / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": "2026-05-20.v1",
                "dataset_id": "d2_sample",
                "status": "ready",
                "source_dataset_id": "d2_sample",
                "snapshot_format": "csv",
                "window": {"start_time": "20240101", "end_time": "20240131"},
                "primary_keys": ["trade_date", "stock_code"],
                "columns": [
                    {"name": "trade_date", "dtype": "date"},
                    {"name": "stock_code", "dtype": "string"},
                    {"name": "close", "dtype": "float64"},
                    {"name": "score", "dtype": "float64"},
                ],
                "row_count": 2,
                "symbol_count": 2,
                "partitions": [{"path": "part-000.csv", "format": "csv", "row_count": 2}],
            },
            ensure_ascii=True,
        ),
        encoding="utf-8",
    )
    return manifest_path


def _write_cli_run_manifest(path: Path, *, dataset_manifest: Path, template_dir: Path, output_root: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "version": "2026-04-26.v1",
                "run_kind": "fixture_batch",
                "workload_id": "w1_ashare_daily_topn_medium_research",
                "benchmark_id": "fixture_batch_benchmark",
                "dataset_manifest": str(dataset_manifest),
                "dataset_id": "fixture_panel",
                "template_dir": str(template_dir),
                "request_id_prefix": "fixture_batch_manifest_cli",
                "start_date": "20260102",
                "end_date": "20260106",
                "forward_return_field": "next_ret_1",
                "top_n": 1,
                "output_root": str(output_root),
                "run_id": "manifest_cli_run_001",
            },
            ensure_ascii=True,
        ),
        encoding="utf-8",
    )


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


def test_cli_preflight_snapshot_outputs_json(tmp_path: Path, capsys) -> None:
    manifest_path = _write_snapshot_manifest(tmp_path)

    exit_code = main(
        [
            "preflight-snapshot",
            "--snapshot-manifest",
            str(manifest_path),
            "--expected-dataset-id",
            "d2_sample",
        ]
    )

    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["ready"] is True
    assert payload["manifest"]["dataset_id"] == "d2_sample"
    assert payload["partition_checks"][0]["actual_row_count"] == 2


def test_cli_export_d2_sample_snapshot_outputs_json(tmp_path: Path, capsys, monkeypatch) -> None:
    from engine_v3 import cli as cli_module

    def _fake_universe():
        return [
            {"stock_code": "300001.SZ", "stock_name": "Alpha"},
            {"stock_code": "688002.SH", "stock_name": "Beta"},
        ]

    def _fake_ohlcv(symbol_code: str, start_date: str, end_date: str, columns):
        return [
            {
                "trade_date": start_date,
                "stock_code": symbol_code,
                "open": 10,
                "high": 11,
                "low": 9,
                "close": 10.5,
                "volume": 1000,
                "amount": 10000,
                "pre_close": 9.8,
                "pct_chg": 1.2,
            }
        ]

    monkeypatch.setattr(cli_module, "_load_default_d2_readers", lambda project_root: (_fake_universe, _fake_ohlcv))

    exit_code = main(
        [
            "export-d2-sample-snapshot",
            "--project-root",
            str(Path(__file__).resolve().parents[1]),
            "--output-root",
            str(tmp_path / "d2_sample"),
            "--start-date",
            "20240102",
            "--end-date",
            "20240103",
            "--max-symbols",
            "2",
        ]
    )

    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["row_count"] == 2
    assert payload["symbol_count"] == 2
    assert payload["preflight"]["ready"] is True
    assert Path(payload["manifest_path"]).exists()
    assert Path(payload["partition_path"]).exists()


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


def test_cli_run_fixture_batch_writes_run_record_with_output_root(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    template_dir = tmp_path / "templates"
    output_root = tmp_path / "runs"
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
            "fixture_cli_run_001",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    run_dir = output_root / "fixture_cli_run_001"
    assert exit_code == 0
    assert payload["run_record"]["run_id"] == "fixture_cli_run_001"
    assert Path(payload["artifact_paths"]["run_record_json"]) == (run_dir / "run_record.json").resolve()
    assert Path(payload["artifact_paths"]["batch_report_json"]).exists()
    assert Path(payload["artifact_paths"]["top_results_json"]).exists()
    assert Path(payload["artifact_paths"]["summary_md"]).exists()
    assert payload["run_record"]["metadata"]["template_dir"] == str(template_dir.resolve())


def test_cli_run_fixture_batch_rejects_output_dir_and_output_root(tmp_path: Path, capsys) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(
            [
                "run-fixture-batch",
                "--dataset-manifest",
                str(tmp_path / "datasets.json"),
                "--dataset-id",
                "fixture_panel",
                "--template-dir",
                str(tmp_path / "templates"),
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
                str(tmp_path / "runs"),
            ]
        )

    captured = capsys.readouterr()
    assert exc_info.value.code == 2
    assert "--output-dir and --output-root cannot be used together" in captured.err


def test_cli_preflight_fixture_batch_manifest_outputs_ready(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-26.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )
    run_manifest = tmp_path / "run_manifest.json"
    _write_cli_run_manifest(
        run_manifest,
        dataset_manifest=manifest_path,
        template_dir=template_dir,
        output_root=tmp_path / "runs",
    )

    exit_code = main(["preflight-fixture-batch-manifest", "--run-manifest", str(run_manifest)])
    payload = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert payload["ready"] is True
    assert payload["template_count"] == 1
    assert payload["manifest"]["workload_id"] == "w1_ashare_daily_topn_medium_research"


def test_cli_run_fixture_batch_manifest_writes_run_record(tmp_path: Path, capsys) -> None:
    fixture_path = Path(__file__).resolve().parent / "fixtures" / "research_fixture.csv"
    manifest_path = _write_dataset_manifest(tmp_path, fixture_path)
    template_dir = tmp_path / "templates"
    output_root = tmp_path / "runs"
    template_dir.mkdir()
    _write_template(
        template_dir / "alpha_top1.json",
        {
            "template_id": "top1_fixture",
            "template_version": "2026-04-26.v1",
            "strategy_id": "alpha_top1",
            "universe_id": "fixture_universe",
            "feature_fields": ["ret_5", "next_ret_1"],
            "filter_expressions": ["ret_5 > 0"],
            "score_expression": "ret_5",
            "top_k": 1,
        },
    )
    run_manifest = tmp_path / "run_manifest.json"
    _write_cli_run_manifest(
        run_manifest,
        dataset_manifest=manifest_path,
        template_dir=template_dir,
        output_root=output_root,
    )

    exit_code = main(["run-fixture-batch-manifest", "--run-manifest", str(run_manifest)])
    payload = json.loads(capsys.readouterr().out)

    run_dir = output_root / "manifest_cli_run_001"
    assert exit_code == 0
    assert payload["run_record"]["run_id"] == "manifest_cli_run_001"
    assert payload["run_record"]["metadata"]["workload_id"] == "w1_ashare_daily_topn_medium_research"
    assert Path(payload["artifact_paths"]["run_record_json"]) == (run_dir / "run_record.json").resolve()
    assert payload["preflight"]["ready"] is True
