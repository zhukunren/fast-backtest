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
    build_local_benchmark_gate,
    build_local_benchmark_leaderboard,
    compare_local_benchmark_batches,
    execute_local_benchmark_batch,
    execute_local_benchmark_workload,
    export_promotion_candidates,
    export_validation_payload,
    select_benchmark_workloads,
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


def _load_json_file(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _load_json_object_file(path: str, *, label: str) -> dict[str, Any]:
    payload = _load_json_file(path)
    if not isinstance(payload, dict):
        raise ValueError(f"{label} must contain a JSON object: {path}")
    return dict(payload)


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


def _selection_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    return {
        'runner_status': str(getattr(args, 'runner_status', '') or '').strip() or None,
        'workload_status': str(getattr(args, 'workload_status', '') or '').strip() or None,
        'dataset_ref': str(getattr(args, 'dataset_ref', '') or '').strip() or None,
        'max_priority': getattr(args, 'max_priority', None),
        'limit': getattr(args, 'limit', None),
    }


def _has_selection_filters(args: argparse.Namespace) -> bool:
    values = _selection_kwargs(args)
    return any(value is not None for value in values.values())


def _resolve_batch_workload_ids(args: argparse.Namespace, runner: BenchmarkRunnerSkeleton) -> list[str]:
    explicit_ids = [str(item or '').strip() for item in list(getattr(args, 'workload_id', []) or []) if str(item or '').strip()]
    has_filters = _has_selection_filters(args)
    if explicit_ids and has_filters:
        raise ValueError('workload-id cannot be combined with workload selection filters')
    if explicit_ids:
        return explicit_ids
    if not has_filters:
        raise ValueError('run-benchmark-batch requires workload-id or at least one workload selection filter')
    selection = select_benchmark_workloads(runner, **_selection_kwargs(args))
    if not selection.selected_workload_ids:
        raise ValueError('no workloads matched the provided selection filters')
    return list(selection.selected_workload_ids)


def _add_selector_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('--runner-status', default='')
    parser.add_argument('--workload-status', default='')
    parser.add_argument('--dataset-ref', default='')
    parser.add_argument('--max-priority', type=int, default=None)
    parser.add_argument('--limit', type=int, default=None)


def _load_rules_file(path: str, *, allowed_keys: set[str]) -> dict[str, Any]:
    raw_path = str(path or "").strip()
    if not raw_path:
        return {}
    payload = _load_json_object_file(raw_path, label="rules-file")
    unknown_keys = sorted((str(key) for key in payload.keys() if str(key) not in allowed_keys), key=str.casefold)
    if unknown_keys:
        raise ValueError(f"rules-file has unsupported keys: {', '.join(unknown_keys)}")
    return payload


def _config_optional_text(payload: Mapping[str, Any], key: str) -> str | None:
    text = str(payload.get(key) or "").strip()
    return text or None


def _config_optional_int(payload: Mapping[str, Any], key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    return int(value)


def _config_optional_float(payload: Mapping[str, Any], key: str) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    return float(value)


def _config_string_list(payload: Mapping[str, Any], key: str) -> list[str] | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError(f"rules-file field must be a JSON array: {key}")
    items = [str(item or "").strip() for item in value]
    return [item for item in items if item]


def _resolve_gate_command_options(args: argparse.Namespace) -> dict[str, Any]:
    rules = _load_rules_file(
        getattr(args, "rules_file", ""),
        allowed_keys={
            "baseline_report",
            "min_final_net_value",
            "max_warning_count",
            "max_failed_template_count",
            "min_delta_vs_baseline",
            "batch_ids",
            "latest_batches",
        },
    )
    cli_batch_ids = [str(item or "").strip() for item in list(getattr(args, "batch_id", []) or []) if str(item or "").strip()]
    cli_latest_batches = getattr(args, "latest_batches", None)
    if cli_batch_ids:
        batch_ids: list[str] | None = cli_batch_ids
        latest_batches = cli_latest_batches
    elif cli_latest_batches is not None:
        batch_ids = None
        latest_batches = cli_latest_batches
    else:
        batch_ids = _config_string_list(rules, "batch_ids")
        latest_batches = _config_optional_int(rules, "latest_batches")

    return {
        "baseline_report": str(getattr(args, "baseline_report", "")).strip() or _config_optional_text(rules, "baseline_report"),
        "min_final_net_value": getattr(args, "min_final_net_value", None)
        if getattr(args, "min_final_net_value", None) is not None
        else _config_optional_float(rules, "min_final_net_value"),
        "max_warning_count": getattr(args, "max_warning_count", None)
        if getattr(args, "max_warning_count", None) is not None
        else _config_optional_int(rules, "max_warning_count"),
        "max_failed_template_count": getattr(args, "max_failed_template_count", None)
        if getattr(args, "max_failed_template_count", None) is not None
        else _config_optional_int(rules, "max_failed_template_count"),
        "min_delta_vs_baseline": getattr(args, "min_delta_vs_baseline", None)
        if getattr(args, "min_delta_vs_baseline", None) is not None
        else _config_optional_float(rules, "min_delta_vs_baseline"),
        "batch_ids": batch_ids,
        "latest_batches": latest_batches,
    }


def _resolve_promotion_command_options(args: argparse.Namespace) -> dict[str, Any]:
    rules = _load_rules_file(
        getattr(args, "rules_file", ""),
        allowed_keys={"top_n"},
    )
    return {
        "top_n": getattr(args, "top_n", None) if getattr(args, "top_n", None) is not None else _config_optional_int(rules, "top_n"),
    }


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
    inspect_dataset.add_argument("--field", action="append", default=[])
    inspect_dataset.add_argument("--start-date", default="")
    inspect_dataset.add_argument("--end-date", default="")
    inspect_dataset.add_argument("--preferred-format", action="append", default=[])
    inspect_dataset.add_argument("--resolve-loader-target", action="store_true")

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
    run_benchmark_batch.add_argument("--workload-id", action="append", default=[])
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
    _add_selector_arguments(run_benchmark_batch)

    select_workloads = subparsers.add_parser(
        "select-benchmark-workloads",
        help="Select benchmark workloads from the manifest using simple filters",
    )
    select_workloads.add_argument("--workload-manifest", default="")
    select_workloads.add_argument("--dataset-manifest", default="")
    select_workloads.add_argument("--project-root", default="")
    _add_selector_arguments(select_workloads)

    compare_benchmark_batches = subparsers.add_parser(
        "compare-benchmark-batches",
        help="Compare two local benchmark batch artifacts",
    )
    compare_benchmark_batches.add_argument("--base-batch", required=True)
    compare_benchmark_batches.add_argument("--target-batch", required=True)
    compare_benchmark_batches.add_argument("--output-dir", required=True)

    aggregate_benchmark_batches = subparsers.add_parser(
        "aggregate-benchmark-batches",
        help="Aggregate local benchmark batches into a leaderboard view",
    )
    aggregate_benchmark_batches.add_argument("--batch-root", required=True)
    aggregate_benchmark_batches.add_argument("--output-dir", required=True)
    aggregate_benchmark_batches.add_argument("--top-n", type=int, default=10)

    gate_benchmark_leaderboard = subparsers.add_parser(
        "gate-benchmark-leaderboard",
        help="Apply a minimal baseline gate to a local benchmark leaderboard artifact",
    )
    gate_benchmark_leaderboard.add_argument("--leaderboard", required=True)
    gate_benchmark_leaderboard.add_argument("--output-dir", required=True)
    gate_benchmark_leaderboard.add_argument("--rules-file", default="")
    gate_benchmark_leaderboard.add_argument("--baseline-report", default="")
    gate_benchmark_leaderboard.add_argument("--batch-id", action="append", default=[])
    gate_benchmark_leaderboard.add_argument("--latest-batches", type=int, default=None)
    gate_benchmark_leaderboard.add_argument("--min-final-net-value", type=float, default=None)
    gate_benchmark_leaderboard.add_argument("--max-warning-count", type=int, default=None)
    gate_benchmark_leaderboard.add_argument("--max-failed-template-count", type=int, default=None)
    gate_benchmark_leaderboard.add_argument("--min-delta-vs-baseline", type=float, default=None)

    export_candidates = subparsers.add_parser(
        "export-promotion-candidates",
        help="Export passed gate items as promotion candidates",
    )
    export_candidates.add_argument("--gate", required=True)
    export_candidates.add_argument("--output-dir", required=True)
    export_candidates.add_argument("--rules-file", default="")
    export_candidates.add_argument("--top-n", type=int, default=None)

    export_validation = subparsers.add_parser(
        "export-validation-payload",
        help="Export promotion candidates as a thin validation handoff payload",
    )
    export_validation.add_argument("--candidates", required=True)
    export_validation.add_argument("--output-dir", required=True)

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
        inspection = inspect_dataset_entry(
            catalog.require(args.dataset_id),
            project_root=project_root,
            requested_fields=[str(item or "").strip() for item in list(args.field or []) if str(item or "").strip()],
            start_date=str(args.start_date or "").strip() or None,
            end_date=str(args.end_date or "").strip() or None,
            preferred_formats=[
                str(item or "").strip() for item in list(args.preferred_format or []) if str(item or "").strip()
            ],
            resolve_loader_target=bool(args.resolve_loader_target),
        )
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
            _resolve_batch_workload_ids(args, runner),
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

    if args.command == "select-benchmark-workloads":
        project_root = _resolve_project_root(args.project_root)
        dataset_catalog = _load_dataset_catalog(args.dataset_manifest, project_root=project_root)
        runner = _load_benchmark_runner(
            args.workload_manifest,
            dataset_catalog=dataset_catalog,
            project_root=project_root,
        )
        selection = select_benchmark_workloads(runner, **_selection_kwargs(args))
        print(json.dumps(selection.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "compare-benchmark-batches":
        report = compare_local_benchmark_batches(
            args.base_batch,
            args.target_batch,
            args.output_dir,
        )
        print(json.dumps(report.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "aggregate-benchmark-batches":
        report = build_local_benchmark_leaderboard(
            args.batch_root,
            args.output_dir,
            top_n=args.top_n,
        )
        print(json.dumps(report.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "gate-benchmark-leaderboard":
        gate_options = _resolve_gate_command_options(args)
        report = build_local_benchmark_gate(
            args.leaderboard,
            args.output_dir,
            baseline_report=gate_options["baseline_report"],
            min_final_net_value=gate_options["min_final_net_value"],
            max_warning_count=gate_options["max_warning_count"],
            max_failed_template_count=gate_options["max_failed_template_count"],
            min_delta_vs_baseline=gate_options["min_delta_vs_baseline"],
            batch_ids=gate_options["batch_ids"],
            latest_batches=gate_options["latest_batches"],
        )
        print(json.dumps(report.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "export-promotion-candidates":
        promotion_options = _resolve_promotion_command_options(args)
        report = export_promotion_candidates(
            args.gate,
            args.output_dir,
            top_n=promotion_options["top_n"],
        )
        print(json.dumps(report.as_dict(), ensure_ascii=True, indent=2))
        return 0

    if args.command == "export-validation-payload":
        report = export_validation_payload(
            args.candidates,
            args.output_dir,
        )
        print(json.dumps(report.as_dict(), ensure_ascii=True, indent=2))
        return 0

    parser.error(f"unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
