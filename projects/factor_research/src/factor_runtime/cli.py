"""Factor authoring, evaluation, and report commands."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from core import package_source_path
from core.contracts.factor_authoring import FactorAuthoring
from core.runtime.artifact_paths import REPOSITORY_ROOT
from factor_runtime import authoring_tools
from factor_runtime.authoring import check_factor_source, invoke_factor_factory, resolve_template_path
from factor_runtime.causality import verify_factor_prefix_causality
from factor_runtime.config import (
    FactorConfig,
    FactorConfigError,
    bind_factor_definition,
    load_factor_config,
    resolve_factor_config_path,
)
from factor_runtime.evaluator import FactorEvaluator
from factor_runtime.input import (
    availability_masks_from_frame,
    base_column_values,
    label_price_columns,
    read_factor_calendar,
    read_factor_panel,
)
from factor_runtime.reporting import invalidate_factor_handoff, load_factor_result, write_factor_artifacts
from factor_runtime.workflow import generate_research_report
from quant_runtime.contracts import RunContract
from quant_runtime.labels import LabelCompiler, LabelGraph, TradingCalendar
from quant_runtime.planning import FeatureCompiler
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef
from quant_runtime.universe import StaticSnapshotUniverseProvider

ROOT = REPOSITORY_ROOT
_authoring: FactorAuthoring = authoring_tools

GENERATED_ROOT = package_source_path(ROOT, "factor_library/generated")
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,79}$")


def _json_dump(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True, default=str))


def _scaffold_source(name: str) -> str:
    return f'''"""Candidate factor module: {name}."""
from __future__ import annotations
from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef
def build_factor():
    graph = FeatureGraph()
    close = BaseRef("close")
    factor_value = graph.add(
        "pct_change",
        (close,),
        output_name="factor_value",
        node_id="factor_value",
        params={{"periods": 20}},
        lookback=20,
        warmup=20,
    )
    definition = FactorDefinition(
        name="{name}",
        primary=factor_value,
        evaluation=FactorEvaluationSpec(horizons=(1, 5, 10, 20), quantiles=5, minimum_breadth=5),
        family="custom",
        title="{name}",
        hypothesis="Replace this hypothesis with the intended causal factor hypothesis.",
        feature="close.pct_change(20)",
        universe_mode="static_snapshot",
        universe_label="静态股票快照",
        read_lookback=20,
        label_tail=20,
        observation_time="close",
        decision_time="next_open",
        label_price="close",
        qualification_comparison="strict",
    )
    return graph, definition

FACTOR_FACTORY = build_factor
'''


def _scaffold_config(name: str) -> str:
    return f"""[factor]
name = {name}
title = {name}
family = custom
source_file = {name}.py
feature = close.pct_change(20)
universe_mode = static_snapshot
universe_prefixes =
universe_label = 静态股票快照
start_date =
end_date =
read_lookback = 20
label_tail = 20
observation_time = close
decision_time = next_open
label_price = close
horizons = 1,5,10,20
quantiles = 5
minimum_breadth = 5
direction = 1
preprocessing =
neutralization =
tie_policy = average_rank_stable_bucket
availability_fields =
missing_value_policy = drop
benchmark =
exact_horizon_policy = calendar_exact
missing_horizon_policy = nan
objective_horizon =
qualification_thresholds = {{}}
qualification_comparison = strict
"""


def command_fields(configured: bool) -> int:
    fields = {
        "raw": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        "derived": ["factor_value"],
        "configured": bool(configured),
        "evidence_tier": "static_universe",
    }
    _json_dump(fields)
    return 0


def command_templates() -> int:
    """List all available factor templates."""
    templates = _authoring.list_templates(ROOT)

    output = {"status": "success", "total_templates": len(templates), "templates": []}

    for template in templates:
        if "error" in template:
            output["templates"].append(
                {
                    "name": template.get("name", "unknown"),
                    "path": template.get("path", "unknown"),
                    "status": "error",
                    "error": template["error"],
                }
            )
        else:
            output["templates"].append(
                {
                    "name": template["name"],
                    "path": template["path"],
                    "module": template["module"],
                    "factor_name": template["factor_name"],
                    "title": template.get("title", "N/A"),
                    "family": template.get("family", "N/A"),
                    "direction": template.get("direction", 1),
                    "horizons": template.get("horizons", []),
                }
            )

    has_errors = any("error" in template for template in templates)
    output["status"] = "error" if has_errors else "success"
    _json_dump(output)
    return 1 if has_errors else 0


def command_scaffold(name: str, *, force: bool) -> int:
    if not _NAME_RE.fullmatch(name):
        raise SystemExit("factor name must match [a-z][a-z0-9_]{0,79}")
    GENERATED_ROOT.mkdir(parents=True, exist_ok=True)
    init_path = GENERATED_ROOT / "__init__.py"
    if not init_path.exists():
        init_path.write_text('"""Generated factor modules."""\n', encoding="utf-8")
    path = GENERATED_ROOT / f"{name}.py"
    config_path = GENERATED_ROOT / f"{name}.config.ini"
    if path.exists() and not force:
        raise SystemExit(f"factor module already exists: {path}; use --force to replace")
    if config_path.exists() and not force:
        raise SystemExit(f"factor config already exists: {config_path}; use --force to replace")
    path.write_text(_scaffold_source(name), encoding="utf-8")
    config_path.write_text(_scaffold_config(name), encoding="utf-8")
    _json_dump(
        {
            "status": "Passed",
            "module": str(path.relative_to(ROOT)).replace("\\", "/"),
            "config": str(config_path.relative_to(ROOT)).replace("\\", "/"),
        }
    )
    return 0


def _load_bound_factor(module: str, *, config_path: str | None = None):
    graph, source_path, definition = invoke_factor_factory(module, repo_root=ROOT)
    resolved_config = resolve_template_path(resolve_factor_config_path(source_path, config_path), repo_root=ROOT)
    config = load_factor_config(resolved_config, expected_name=definition.name)
    if source_path.name != config.source_file:
        raise FactorConfigError(f"config source_file {config.source_file!r} does not match source {source_path.name!r}")
    bound_definition = bind_factor_definition(definition, config)
    return graph, source_path, bound_definition, config, resolved_config


def command_check(module: str, *, config_path: str | None = None) -> int:
    try:
        check = check_factor_source(module, repo_root=ROOT)
        if not check.valid:
            payload: dict[str, Any] = {
                "status": check.status,
                "diagnostics": list(check.diagnostics),
                "source_path": check.source_path,
            }
        else:
            graph, path, definition, config, resolved_config = _load_bound_factor(module, config_path=config_path)
            plan = FeatureCompiler().compile(graph)
            if definition.primary not in {node.output for node in graph.nodes}:
                raise ValueError("FactorDefinition.primary is not a graph output")
            payload = {
                "status": "Passed",
                "module": path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path),
                "config": str(resolved_config.relative_to(ROOT)).replace("\\", "/")
                if resolved_config.is_relative_to(ROOT)
                else str(resolved_config),
                "config_canonical_hash": config.config_canonical_hash,
                "factor_definition_hash": definition.identity_hash(),
                "feature_graph_hash": plan.graph_hash,
                "nodes": len(plan.nodes),
            }
    except Exception as exc:
        payload = {"status": "Invalid", "diagnostics": [f"config/compile: {exc}"]}
    _json_dump(payload)
    return 0 if payload["status"] == "Passed" else 1


def _read_panel_file(path: Path) -> pd.DataFrame:
    return read_factor_panel(path)


def _read_panel(frame: pd.DataFrame, *, config: FactorConfig, calendar_values: Sequence[object]) -> pd.DataFrame:
    calendar = (
        pd.DatetimeIndex(pd.to_datetime(list(calendar_values), errors="raise").normalize()).unique().sort_values()
    )
    lower = 0
    upper = len(calendar) - 1
    if config.start_date:
        start = pd.Timestamp(config.start_date)
        if start not in calendar:
            raise ValueError(f"config start_date is absent from trading calendar: {config.start_date}")
        lower = max(0, int(calendar.get_loc(start)) - config.read_lookback)
    if config.end_date:
        end = pd.Timestamp(config.end_date)
        if end not in calendar:
            raise ValueError(f"config end_date is absent from trading calendar: {config.end_date}")
        upper = min(len(calendar) - 1, int(calendar.get_loc(end)) + int(config.label_tail))
    selected_dates = set(calendar[lower : upper + 1])
    filtered = frame[frame["trade_date"].isin(selected_dates)].copy()
    if filtered.empty:
        raise ValueError("panel has no rows in the config-selected window")
    return filtered.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)


def _normalized_cli_date(value: str | None) -> str:
    if not value:
        return ""
    return pd.Timestamp(pd.to_datetime(value, errors="raise")).normalize().strftime("%Y-%m-%d")


def _assert_cli_matches_config(args: argparse.Namespace, config: FactorConfig) -> None:
    for argument, configured, label in (
        (args.start_date, config.start_date, "start_date"),
        (args.end_date, config.end_date, "end_date"),
    ):
        if argument is not None and _normalized_cli_date(argument) != configured:
            raise FactorConfigError(f"CLI {label} does not match config.ini")
    if args.horizons.strip():
        requested = tuple(sorted({int(item.strip()) for item in args.horizons.split(",") if item.strip()}))
        if requested != config.horizons:
            raise FactorConfigError("CLI horizons do not match config.ini")
    if args.objective_horizon is not None and args.objective_horizon != config.objective_horizon:
        raise FactorConfigError("CLI objective horizon does not match config.ini")
    requested_thresholds = {"min_mean_rank_ic": args.min_mean_rank_ic, "min_rank_ic_ir": args.min_rank_ic_ir}
    for name, value in requested_thresholds.items():
        if value is not None and config.qualification_thresholds.get(name) != value:
            raise FactorConfigError(f"CLI {name} does not match config.ini")


def command_scaffold_template(
    template_name: str,
    output_name: str,
    periods: int | None = None,
    direction: int | None = None,
    horizons: str | None = None,
) -> int:
    """Create a new factor from a template."""
    overrides = {}

    if periods is not None:
        overrides["periods"] = periods

    if direction is not None:
        overrides["direction"] = direction

    if horizons is not None:
        try:
            overrides["horizons"] = [int(h.strip()) for h in horizons.split(",")]
        except ValueError:
            _json_dump({"status": "error", "message": "horizons must be comma-separated positive integers"})
            return 1

    result = _authoring.scaffold_from_template(
        template_name, output_name, repo_root=ROOT, overrides=overrides if overrides else None
    )

    if result["status"] == "error":
        _json_dump(result)
        return 1

    _json_dump(
        {
            "status": "success",
            "output_path": result["output_path"],
            "config_path": result["config_path"],
            "module": result["module"],
            "source_lines": result["source_lines"],
        }
    )
    return 0


def command_compare(modules: list[str]) -> int:
    """Compare factor definitions."""
    if len(modules) < 2:
        _json_dump({"status": "error", "message": "At least 2 modules required for comparison"})
        return 1

    result = _authoring.compare_factor_definitions(modules, repo_root=ROOT)
    _json_dump(result)
    return 1 if any("error" in factor for factor in result["factors"]) else 0


def command_report(args: argparse.Namespace) -> int:
    """Generate research report from factor results."""
    results = []
    for path_str in args.inputs:
        path = Path(path_str)
        summary_path = path / "summary.json" if path.is_dir() else path

        if not summary_path.exists():
            _json_dump({"status": "error", "message": f"Summary file not found: {summary_path}"})
            return 1

        try:
            results.append(load_factor_result(path))
        except Exception as exc:
            _json_dump({"status": "error", "message": f"Failed to load {summary_path}: {exc}"})
            return 1

    if not results:
        _json_dump({"status": "error", "message": "No valid results found"})
        return 1

    output_path = Path(args.output) if args.output else None
    try:
        report = generate_research_report(results, output_path=output_path)
    except Exception as exc:
        _json_dump({"status": "error", "message": f"Failed to generate report: {exc}"})
        return 1

    if output_path:
        _json_dump(
            {
                "status": "success",
                "report_path": str(output_path),
                "total_factors": report["total_factors"],
                "classification_counts": report["classification_counts"],
            }
        )
    else:
        _json_dump(report)

    return 0


def command_evaluate(args: argparse.Namespace) -> int:
    try:
        invalidate_factor_handoff(args.output)
        return _evaluate_factor(args)
    except Exception as exc:
        payload = {
            "status": "Invalid",
            "diagnostics": [f"{type(exc).__name__}: {exc}"],
            "evidence_tier": "static_universe",
        }
        try:
            output = Path(args.output)
            output.mkdir(parents=True, exist_ok=True)
            (output / "summary.json").write_text(
                json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        except OSError:
            pass
        _json_dump(payload)
        return 1


def _evaluate_factor(args: argparse.Namespace) -> int:
    check = check_factor_source(args.module, repo_root=ROOT)
    if not check.valid:
        raise FactorConfigError("source check failed: " + "; ".join(check.diagnostics))
    graph, source_path, definition, config, resolved_config = _load_bound_factor(args.module, config_path=args.config)
    _assert_cli_matches_config(args, config)
    raw_panel = _read_panel_file(Path(args.panel))
    calendar_values = (
        read_factor_calendar(Path(args.calendar))
        if args.calendar
        else raw_panel["trade_date"].drop_duplicates().tolist()
    )
    if set(raw_panel["trade_date"]) - set(calendar_values):
        raise ValueError("trading calendar does not contain panel dates")
    panel = _read_panel(raw_panel, config=config, calendar_values=calendar_values)
    panel, entry_column, exit_column, adjustment = label_price_columns(
        panel, entry_price=config.label_entry_price, label_price=config.label_price
    )
    benchmark_ref = benchmark_target_ref = None
    if config.benchmark:
        exit_phase = config.label_price.removeprefix("adj_")
        if config.label_entry_price == exit_phase:
            benchmark_ref = benchmark_target_ref = BaseRef(config.benchmark)
        else:
            benchmark_ref = BaseRef(f"{config.benchmark}_{config.label_entry_price}")
            benchmark_target_ref = BaseRef(f"{config.benchmark}_{exit_phase}")
        if not {benchmark_ref.name, benchmark_target_ref.name}.issubset(panel.columns):
            raise ValueError("factor excess-return labels require benchmark prices for both execution phases")
    availability_masks = availability_masks_from_frame(panel, config.availability_fields)
    initial_row_space = RowSpace.from_frame(panel, trading_dates=calendar_values, availability_masks=availability_masks)
    provider = StaticSnapshotUniverseProvider(initial_row_space.stock_codes, code_prefixes=config.universe_prefixes)
    universe = provider.resolve(initial_row_space, start_date=config.start_date, end_date=config.end_date)
    canonical_panel = panel.copy()
    canonical_panel["stock_code"] = canonical_panel["stock_code"].map(lambda value: str(value).upper())
    row_space = RowSpace.from_frame(
        canonical_panel,
        trading_dates=calendar_values,
        universe_mask=universe.mask,
        availability_masks=availability_masks,
    ).with_horizons(definition.evaluation.horizons)
    base_store = BaseColumnStore(row_space)
    label_columns = {entry_column, exit_column}
    if benchmark_ref is not None and benchmark_target_ref is not None:
        label_columns.update((benchmark_ref.name, benchmark_target_ref.name))
    for column in sorted(set(panel.columns) - {"trade_date", "stock_code"}, key=str.casefold):
        dtype = "float64" if column in label_columns or pd.api.types.is_numeric_dtype(panel[column]) else "object"
        base_store.register(BaseRef(column, dtype=dtype), base_column_values(panel[column], dtype=dtype))
    base_store.seal()
    feature_plan = FeatureCompiler().compile(graph)
    feature_store = feature_plan.execute(base_store)
    causality = verify_factor_prefix_causality(
        feature_plan=feature_plan,
        feature_store=feature_store,
        feature_refs=(definition.primary, *definition.exposure_refs),
        frame=canonical_panel,
        calendar_values=calendar_values,
        row_space=row_space,
        base_refs=tuple(ref for ref in base_store.refs if isinstance(ref, BaseRef)),
    )
    label_graph = LabelGraph()
    label_refs = {
        horizon: label_graph.add_forward_return(
            BaseRef(entry_column),
            BaseRef(exit_column),
            horizon=horizon,
            entry_offset=config.label_entry_offset,
            target_offset=config.label_target_offset(horizon),
            output_name=f"forward_return_{horizon}",
            node_id=f"forward_return_{horizon}",
            benchmark_ref=benchmark_ref,
            benchmark_target_ref=benchmark_target_ref,
        )
        for horizon in definition.evaluation.horizons
    }
    label_plan = LabelCompiler().compile(label_graph)
    calendar = TradingCalendar.from_values(calendar_values)
    labels = label_plan.execute(base_store, row_space=row_space, calendar=calendar)
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    with Path(args.panel).open("rb") as panel_handle:
        panel_hash = hashlib.file_digest(panel_handle, "sha256").hexdigest()
    contract = RunContract(
        dataset_id=Path(args.panel).name,
        dataset_content_hash=panel_hash,
        stock_snapshot_hash=universe.evidence.stock_snapshot_sha256,
        stock_code_list_hash=universe.evidence.stock_code_list_sha256,
        trading_calendar_identity=calendar.identity,
        feature_graph_hash=feature_plan.graph_hash,
        label_graph_hash=label_plan.graph_hash,
        custom_kernel_source_hash=source_hash,
        universe=universe.evidence,
        **(config.run_contract_fields() | {"price_adjustment": adjustment}),
    )
    objective = config.qualification_objective()
    result = FactorEvaluator().evaluate(
        definition=definition,
        feature_store=feature_store,
        label_store=labels,
        row_space=row_space,
        label_refs_by_horizon=label_refs,
        run_contract=contract,
        objective=objective,
        causality=causality,
    )
    artifact_paths = write_factor_artifacts(
        result,
        args.output,
        source=source_path.read_text(encoding="utf-8"),
        source_hash=source_hash,
        config=resolved_config.read_text(encoding="utf-8"),
        config_hash=hashlib.sha256(resolved_config.read_bytes()).hexdigest(),
    )
    _json_dump(
        {
            "status": result.classification,
            "summary": artifact_paths["summary"],
            "run_contract_hash": result.run_contract_hash,
            "config_canonical_hash": config.config_canonical_hash,
            "config": str(resolved_config),
            "factor_definition_hash": result.factor_definition_hash,
            "metrics": [metric.to_dict() for metric in result.metrics],
            "evidence": result.evidence.to_dict(),
        }
    )
    return 0 if result.classification in {"Passed", "Unmet", "Diagnostic"} else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Candidate Codex factor research facade")
    subparsers = parser.add_subparsers(dest="command", required=True)

    fields = subparsers.add_parser("fields", help="Show factor fields schema")
    fields.add_argument("--configured", action="store_true")

    subparsers.add_parser("templates", help="List all available factor templates")

    scaffold = subparsers.add_parser("scaffold", help="Create factor from minimal template")
    scaffold.add_argument("--name", required=True)
    scaffold.add_argument("--force", action="store_true")

    scaffold_template = subparsers.add_parser(
        "scaffold-template", help="Create factor from template with parameter overrides"
    )
    scaffold_template.add_argument("template_name", help="Template name (e.g., momentum_template)")
    scaffold_template.add_argument("output_name", help="Output factor name")
    scaffold_template.add_argument("--periods", type=int, help="Override periods parameter")
    scaffold_template.add_argument(
        "--direction", type=int, choices=[1, -1], help="Factor direction: 1 (long high values) or -1 (long low values)"
    )
    scaffold_template.add_argument("--horizons", help="Comma-separated horizon list (e.g., '1,5,10,20')")

    compare = subparsers.add_parser("compare", help="Compare factor definitions")
    compare.add_argument("modules", nargs="+", help="Factor module names to compare")

    report = subparsers.add_parser("report", help="Generate research report from results")
    report.add_argument("inputs", nargs="+", help="Result directories or summary.json files")
    report.add_argument("--output", help="Output path for report JSON (default: print to stdout)")

    check = subparsers.add_parser("check", help="Check factor source and config")
    check.add_argument("--module", required=True)
    check.add_argument("--config")

    evaluate = subparsers.add_parser("evaluate", help="Evaluate factor on panel data")
    evaluate.add_argument("--module", required=True)
    evaluate.add_argument("--panel", required=True)
    evaluate.add_argument("--calendar")
    evaluate.add_argument("--config")
    evaluate.add_argument("--output", default="output/factor_runtime")
    evaluate.add_argument("--start-time", dest="start_date")
    evaluate.add_argument("--end-time", dest="end_date")
    evaluate.add_argument("--horizons", default="")
    evaluate.add_argument("--objective-horizon", type=int)
    evaluate.add_argument("--min-mean-rank-ic", type=float)
    evaluate.add_argument("--min-rank-ic-ir", type=float)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "fields":
        return command_fields(args.configured)
    if args.command == "templates":
        return command_templates()
    if args.command == "scaffold":
        return command_scaffold(args.name, force=args.force)
    if args.command == "scaffold-template":
        return command_scaffold_template(
            args.template_name, args.output_name, periods=args.periods, direction=args.direction, horizons=args.horizons
        )
    if args.command == "compare":
        return command_compare(args.modules)
    if args.command == "report":
        return command_report(args)
    if args.command == "check":
        return command_check(args.module, config_path=args.config)
    if args.command == "evaluate":
        return command_evaluate(args)
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
