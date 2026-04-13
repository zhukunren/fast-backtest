"""Local CLI for the Engine V3 incubation track."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from engine_v3.api import ResearchRequest
from engine_v3.benchmarks import (
    BenchmarkRunnerSkeleton,
    compare_local_benchmark_batches,
    execute_local_benchmark_batch,
    execute_local_benchmark_workload,
)
from engine_v3.compiler import TemplateCompilerPlaceholder
from engine_v3.data import DatasetCatalog, inspect_dataset_entry
from engine_v3.research import (
    BatchTemplateInput,
    FixtureResearchEngine,
    run_fixture_batch,
    write_batch_report_artifacts,
    write_batch_run_record,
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


def _resolve_project_root(value: str) -> Path | None:
    text = str(value or "").strip()
    if not text:
        return None
    return Path(text)


def _load_dataset_catalog(path: str, *, project_root: Path | None) -> DatasetCatalog:
    manifest_path = str(path or "").strip()
    if manifest_path:
        return DatasetCatalog.from_manifest_path(manifest_path)
    return DatasetCatalog.load_default(project_root=project_root)


def _load_benchmark_runner(
    path: str,
    *,
    dataset_catalog: DatasetCatalog,
    project_root: Path | None,
) -> BenchmarkRunnerSkeleton:
    manifest_path = str(path or "").strip()
    if manifest_path:
        return BenchmarkRunnerSkeleton.from_manifest_path(manifest_path, dataset_catalog=dataset_catalog)
    return BenchmarkRunnerSkeleton.load_default(project_root=project_root)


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

    run_benchmark = subparsers.add_parser(
        "run-benchmark-workload",
        help="Run the local fixture-backed benchmark execution entry for one workload",
    )
    run_benchmark.add_argument("--workload-id", required=True)
    run_benchmark.add_argument("--template-dir", required=True)
    run_benchmark.add_argument("--output-root", required=True)
    run_benchmark.add_argument("--workload-manifest", default="")
    run_benchmark.add_argument("--dataset-manifest", default="")
    run_benchmark.add_argument("--dataset-id", default="")
    run_benchmark.add_argument("--request-id-prefix", default="")
    run_benchmark.add_argument("--forward-return-field", default="next_ret_1")
    run_benchmark.add_argument("--top-n", type=int, default=3)
    run_benchmark.add_argument("--run-id", default="")
    run_benchmark.add_argument("--project-root", default="")

    run_benchmark_batch = subparsers.add_parser(
        "run-benchmark-batch",
        help="Run a local benchmark batch across multiple workloads",
    )
    run_benchmark_batch.add_argument("--workload-id", action="append", required=True)
    run_benchmark_batch.add_argument("--template-dir", required=True)
    run_benchmark_batch.add_argument("--output-root", required=True)
    run_benchmark_batch.add_argument("--workload-manifest", default="")
    run_benchmark_batch.add_argument("--dataset-manifest", default="")
    run_benchmark_batch.add_argument("--dataset-id", default="")
    run_benchmark_batch.add_argument("--request-id-prefix", default="")
    run_benchmark_batch.add_argument("--forward-return-field", default="next_ret_1")
    run_benchmark_batch.add_argument("--top-n", type=int, default=3)
    run_benchmark_batch.add_argument("--batch-id", default="")
    run_benchmark_batch.add_argument("--project-root", default="")

    compare_benchmark_batches = subparsers.add_parser(
        "compare-benchmark-batches",
        help="Compare two local benchmark batch artifacts",
    )
    compare_benchmark_batches.add_argument("--base-batch", required=True)
    compare_benchmark_batches.add_argument("--target-batch", required=True)
    compare_benchmark_batches.add_argument("--output-dir", required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "dry-run-workload":
        project_root = _resolve_project_root(args.project_root)
        runner = BenchmarkRunnerSkeleton.load_default(project_root=project_root)
        print(json.dumps(runner.dry_run(args.workload_id), ensure_ascii=True, indent=2))
        return 0

    if args.command == "inspect-dataset":
        project_root = _resolve_project_root(args.project_root)
        catalog = _load_dataset_catalog(args.dataset_manifest, project_root=project_root)
        inspection = inspect_dataset_entry(catalog.require(args.dataset_id), project_root=project_root)
        print(json.dumps(inspection.as_dict(), ensure_ascii=True, indent=2))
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
        output_dir = str(args.output_dir).strip()
        output_root = str(args.output_root).strip()
        if output_dir and output_root:
            raise ValueError("output-dir and output-root cannot be used together")
        if output_root:
            run_record = write_batch_run_record(
                report,
                output_root,
                top_n=args.top_n,
                run_id=str(args.run_id).strip() or None,
            )
            payload["artifact_paths"] = dict(run_record.artifact_paths)
            payload["run_record"] = run_record.as_dict()
        elif output_dir:
            artifacts = write_batch_report_artifacts(report, output_dir, top_n=args.top_n)
            payload["artifact_paths"] = artifacts.as_dict()
            payload["run_record"] = None
        else:
            payload["artifact_paths"] = {}
            payload["run_record"] = None
        print(json.dumps(payload, ensure_ascii=True, indent=2))
        return 0

    if args.command == "run-benchmark-workload":
        project_root = _resolve_project_root(args.project_root)
        dataset_catalog = _load_dataset_catalog(args.dataset_manifest, project_root=project_root)
        runner = _load_benchmark_runner(
            args.workload_manifest,
            dataset_catalog=dataset_catalog,
            project_root=project_root,
        )
        template_inputs = _load_template_inputs_from_dir(args.template_dir)
        execution = execute_local_benchmark_workload(
            runner,
            args.workload_id,
            template_inputs,
            args.output_root,
            dataset_id=str(args.dataset_id).strip() or None,
            request_id_prefix=str(args.request_id_prefix).strip() or None,
            forward_return_field=args.forward_return_field,
            top_n=args.top_n,
            run_id=str(args.run_id).strip() or None,
            project_root=project_root,
        )
        print(json.dumps(execution.as_dict(top_n=args.top_n), ensure_ascii=True, indent=2))
        return 0

    if args.command == "run-benchmark-batch":
        project_root = _resolve_project_root(args.project_root)
        dataset_catalog = _load_dataset_catalog(args.dataset_manifest, project_root=project_root)
        runner = _load_benchmark_runner(
            args.workload_manifest,
            dataset_catalog=dataset_catalog,
            project_root=project_root,
        )
        template_inputs = _load_template_inputs_from_dir(args.template_dir)
        report = execute_local_benchmark_batch(
            runner,
            list(args.workload_id),
            template_inputs,
            args.output_root,
            dataset_id=str(args.dataset_id).strip() or None,
            request_id_prefix=str(args.request_id_prefix).strip() or None,
            forward_return_field=args.forward_return_field,
            top_n=args.top_n,
            batch_id=str(args.batch_id).strip() or None,
            project_root=project_root,
        )
        print(json.dumps(report.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "compare-benchmark-batches":
        report = compare_local_benchmark_batches(
            args.base_batch,
            args.target_batch,
            args.output_dir,
        )
        print(json.dumps(report.as_dict(), ensure_ascii=True, indent=2))
        return 0

    parser.error(f"unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
