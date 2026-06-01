"""Local CLI for the Engine V3 incubation track."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from engine_v3.api import ResearchRequest
from engine_v3.benchmarks import BenchmarkRunnerSkeleton
from engine_v3.compiler import TemplateCompilerPlaceholder
from engine_v3.data import (
    D2_DATASET_ID,
    DEFAULT_D2_SAMPLE_COLUMNS,
    DEFAULT_D2_SAMPLE_END_DATE,
    DEFAULT_D2_SAMPLE_MAX_SYMBOLS,
    DEFAULT_D2_SAMPLE_SCAN_LIMIT,
    DEFAULT_D2_SAMPLE_START_DATE,
    DatasetCatalog,
    export_d2_sample_snapshot,
    inspect_dataset_entry,
    preflight_snapshot_manifest,
)
from engine_v3.research import (
    BatchTemplateInput,
    FixtureResearchEngine,
    FixtureBatchRunManifest,
    InvalidFixtureBatchRunManifestError,
    execute_fixture_batch_run_manifest,
    preflight_fixture_batch_run_manifest,
    run_fixture_batch,
    write_batch_report_artifacts,
    write_fixture_batch_run_record,
)


def _load_json_file(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _load_template_inputs_from_dir(path: str) -> list[BatchTemplateInput]:
    root = Path(path)
    if not root.is_dir():
        raise ValueError(f"template dir does not exist: {path}")
    template_paths = sorted(root.glob("*.json"), key=lambda item: item.name.casefold())
    if not template_paths:
        raise ValueError(f"template dir has no json files: {path}")
    return [BatchTemplateInput(template_ref=item.name, payload=_load_json_file(str(item))) for item in template_paths]


def _load_default_d2_readers(project_root: Path):
    repo_root = project_root.resolve().parents[1]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    try:
        from config import get_config
        from data import get_all_stocks, read_ohlcv_from_mysql
    except Exception as exc:
        raise RuntimeError(f"main project data readers are unavailable: {exc}") from exc

    cfg = get_config(reload=True)

    def _stock_universe_reader():
        return get_all_stocks(cfg=cfg)

    def _ohlcv_reader(symbol_code: str, start_date: str, end_date: str, columns):
        return read_ohlcv_from_mysql(
            symbol_code,
            "stock",
            start_date=start_date,
            end_date=end_date,
            cfg=cfg,
        )

    return _stock_universe_reader, _ohlcv_reader


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Engine V3 local incubation CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    dry_run = subparsers.add_parser("dry-run-workload", help="Show a workload dry-run payload")
    dry_run.add_argument("--workload-id", required=True)
    dry_run.add_argument("--project-root", default="")

    inspect_dataset = subparsers.add_parser("inspect-dataset", help="Inspect a dataset manifest entry")
    inspect_dataset.add_argument("--dataset-id", required=True)
    inspect_dataset.add_argument("--dataset-manifest", default="")
    inspect_dataset.add_argument("--project-root", default="")

    preflight_snapshot = subparsers.add_parser(
        "preflight-snapshot",
        help="Preflight a materialized snapshot manifest",
    )
    preflight_snapshot.add_argument("--snapshot-manifest", required=True)
    preflight_snapshot.add_argument("--expected-dataset-id", default="")

    export_d2 = subparsers.add_parser(
        "export-d2-sample-snapshot",
        help="Export a D2 sample snapshot and validate it with snapshot preflight",
    )
    export_d2.add_argument("--dataset-manifest", default="")
    export_d2.add_argument("--project-root", default="")
    export_d2.add_argument("--output-root", default="")
    export_d2.add_argument("--start-date", default=DEFAULT_D2_SAMPLE_START_DATE)
    export_d2.add_argument("--end-date", default=DEFAULT_D2_SAMPLE_END_DATE)
    export_d2.add_argument("--max-symbols", type=int, default=DEFAULT_D2_SAMPLE_MAX_SYMBOLS)
    export_d2.add_argument("--scan-limit", type=int, default=DEFAULT_D2_SAMPLE_SCAN_LIMIT)
    export_d2.add_argument("--created-at", default="")

    compile_template = subparsers.add_parser("compile-template", help="Compile a template JSON file to StrategyIR")
    compile_template.add_argument("--template-file", required=True)

    run_fixture = subparsers.add_parser("run-fixture", help="Run the fixture research engine")
    run_fixture.add_argument("--dataset-manifest", required=True)
    run_fixture.add_argument("--dataset-id", required=True)
    run_fixture.add_argument("--template-file", required=True)
    run_fixture.add_argument("--request-id", required=True)
    run_fixture.add_argument("--start-date", required=True)
    run_fixture.add_argument("--end-date", required=True)
    run_fixture.add_argument("--benchmark-id", required=True)
    run_fixture.add_argument("--forward-return-field", default="next_ret_1")

    run_fixture_batch_cmd = subparsers.add_parser("run-fixture-batch", help="Run a local fixture batch research job")
    run_fixture_batch_cmd.add_argument("--dataset-manifest", required=True)
    run_fixture_batch_cmd.add_argument("--dataset-id", required=True)
    run_fixture_batch_cmd.add_argument("--template-dir", required=True)
    run_fixture_batch_cmd.add_argument("--request-id-prefix", required=True)
    run_fixture_batch_cmd.add_argument("--start-date", required=True)
    run_fixture_batch_cmd.add_argument("--end-date", required=True)
    run_fixture_batch_cmd.add_argument("--benchmark-id", required=True)
    run_fixture_batch_cmd.add_argument("--forward-return-field", default="next_ret_1")
    run_fixture_batch_cmd.add_argument("--top-n", type=int, default=3)
    run_fixture_batch_cmd.add_argument("--output-dir", default="")
    run_fixture_batch_cmd.add_argument("--output-root", default="")
    run_fixture_batch_cmd.add_argument("--run-id", default="")

    preflight_manifest = subparsers.add_parser(
        "preflight-fixture-batch-manifest",
        help="Preflight a manifest-backed fixture batch run",
    )
    preflight_manifest.add_argument("--run-manifest", required=True)

    run_manifest = subparsers.add_parser(
        "run-fixture-batch-manifest",
        help="Run a manifest-backed local fixture batch research job",
    )
    run_manifest.add_argument("--run-manifest", required=True)
    run_manifest.add_argument("--output-root", default="")
    run_manifest.add_argument("--run-id", default="")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "dry-run-workload":
        project_root = Path(args.project_root) if str(args.project_root).strip() else None
        runner = BenchmarkRunnerSkeleton.load_default(project_root=project_root)
        print(json.dumps(runner.dry_run(args.workload_id), ensure_ascii=True, indent=2))
        return 0

    if args.command == "inspect-dataset":
        project_root = Path(args.project_root) if str(args.project_root).strip() else None
        if str(args.dataset_manifest).strip():
            catalog = DatasetCatalog.from_manifest_path(args.dataset_manifest)
        else:
            catalog = DatasetCatalog.load_default(project_root=project_root)
        inspection = inspect_dataset_entry(catalog.require(args.dataset_id), project_root=project_root)
        print(json.dumps(inspection.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "preflight-snapshot":
        preflight = preflight_snapshot_manifest(
            args.snapshot_manifest,
            expected_dataset_id=str(args.expected_dataset_id).strip() or None,
        )
        print(json.dumps(preflight.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "export-d2-sample-snapshot":
        project_root = Path(args.project_root) if str(args.project_root).strip() else Path(__file__).resolve().parents[2]
        if str(args.dataset_manifest).strip():
            catalog = DatasetCatalog.from_manifest_path(args.dataset_manifest)
        else:
            catalog = DatasetCatalog.load_default(project_root=project_root)
        stock_universe_reader, ohlcv_reader = _load_default_d2_readers(project_root)
        result = export_d2_sample_snapshot(
            catalog.require(D2_DATASET_ID),
            project_root=project_root,
            output_root=Path(args.output_root) if str(args.output_root).strip() else None,
            start_date=args.start_date,
            end_date=args.end_date,
            max_symbols=args.max_symbols,
            scan_limit=args.scan_limit,
            created_at=str(args.created_at).strip() or None,
            columns=DEFAULT_D2_SAMPLE_COLUMNS,
            stock_universe_reader=stock_universe_reader,
            ohlcv_reader=ohlcv_reader,
        )
        print(json.dumps(result.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "compile-template":
        payload = _load_json_file(args.template_file)
        ir = TemplateCompilerPlaceholder().compile_mapping(payload)
        print(json.dumps(asdict(ir), ensure_ascii=True, indent=2))
        return 0

    if args.command == "run-fixture":
        catalog = DatasetCatalog.from_manifest_path(args.dataset_manifest)
        template_payload = _load_json_file(args.template_file)
        ir = TemplateCompilerPlaceholder().compile_mapping(template_payload)
        request = ResearchRequest(
            request_id=args.request_id,
            strategy_ir=ir,
            dataset_id=args.dataset_id,
            start_date=args.start_date,
            end_date=args.end_date,
            benchmark_id=args.benchmark_id,
            metadata={"forward_return_field": args.forward_return_field},
        )
        result = FixtureResearchEngine().run(request, dataset_catalog=catalog)
        print(json.dumps(asdict(result), ensure_ascii=True, indent=2))
        return 0

    if args.command == "run-fixture-batch":
        output_dir = str(args.output_dir).strip()
        output_root = str(args.output_root).strip()
        if output_dir and output_root:
            parser.error("--output-dir and --output-root cannot be used together")

        catalog = DatasetCatalog.from_manifest_path(args.dataset_manifest)
        template_inputs = _load_template_inputs_from_dir(args.template_dir)
        report = run_fixture_batch(
            template_inputs,
            dataset_catalog=catalog,
            dataset_id=args.dataset_id,
            start_date=args.start_date,
            end_date=args.end_date,
            benchmark_id=args.benchmark_id,
            forward_return_field=args.forward_return_field,
            request_id_prefix=args.request_id_prefix,
        )
        payload = report.as_dict(top_n=args.top_n)
        if output_root:
            run_record = write_fixture_batch_run_record(
                report,
                output_root,
                run_id=args.run_id,
                top_n=args.top_n,
                metadata={
                    "start_date": args.start_date,
                    "end_date": args.end_date,
                    "forward_return_field": args.forward_return_field,
                    "template_dir": str(Path(args.template_dir).resolve()),
                },
            )
            payload["artifact_paths"] = dict(run_record.artifact_paths)
            payload["run_record"] = run_record.as_dict()
        elif output_dir:
            artifacts = write_batch_report_artifacts(report, output_dir, top_n=args.top_n)
            payload["artifact_paths"] = artifacts.as_dict()
            payload["run_record"] = {}
        else:
            payload["artifact_paths"] = {}
            payload["run_record"] = {}
        print(json.dumps(payload, ensure_ascii=True, indent=2))
        return 0

    if args.command == "preflight-fixture-batch-manifest":
        manifest = FixtureBatchRunManifest.from_path(args.run_manifest)
        preflight = preflight_fixture_batch_run_manifest(manifest)
        print(json.dumps(preflight.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "run-fixture-batch-manifest":
        manifest = FixtureBatchRunManifest.from_path(args.run_manifest)
        output_root = str(args.output_root).strip() or None
        run_id = str(args.run_id).strip() or None
        try:
            result = execute_fixture_batch_run_manifest(
                manifest,
                output_root=output_root,
                run_id=run_id,
            )
        except InvalidFixtureBatchRunManifestError as exc:
            parser.error(str(exc))
        print(json.dumps(result.as_dict(), ensure_ascii=True, indent=2))
        return 0

    parser.error(f"unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
