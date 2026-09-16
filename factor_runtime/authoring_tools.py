"""Enhanced factor authoring tools for researchers."""
from __future__ import annotations

import ast
import json
from collections.abc import Mapping
from pathlib import Path
import re
import tempfile
from typing import Any

from quant_runtime.features import FeatureGraph
from quant_runtime.planning import FeatureCompiler

from .authoring import (
    AuthoringCheck,
    check_factor_source,
    invoke_factor_factory,
    load_factor_factory,
)
from .config import bind_factor_definition, load_factor_config, resolve_factor_config_path
from .contracts import FactorDefinition


_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,79}$")


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _definition_config(definition: Any, output_name: str) -> str:
    evaluation = definition.evaluation
    thresholds = _plain(definition.qualification_thresholds or {})
    neutralization = _plain(definition.neutralization or {})
    return (
        "[factor]\n"
        f"name = {definition.name}\n"
        f"title = {definition.title or definition.name}\n"
        f"family = {definition.family}\n"
        f"source_file = {output_name}.py\n"
        f"feature = {definition.feature or ''}\n"
        f"universe_mode = {definition.universe_mode or 'static_snapshot'}\n"
        f"universe_prefixes = {','.join(definition.universe_prefixes)}\n"
        f"universe_label = {definition.universe_label or '静态股票快照'}\n"
        f"start_date = {definition.start_date or ''}\n"
        f"end_date = {definition.end_date or ''}\n"
        f"read_lookback = {definition.read_lookback or 0}\n"
        f"label_tail = {definition.label_tail if definition.label_tail is not None else max(evaluation.horizons)}\n"
        f"observation_time = {definition.observation_time or 'close'}\n"
        f"decision_time = {definition.decision_time or 'next_open'}\n"
        f"label_price = {definition.label_price or 'close'}\n"
        f"horizons = {','.join(str(item) for item in evaluation.horizons)}\n"
        f"quantiles = {evaluation.quantiles}\n"
        f"minimum_breadth = {evaluation.minimum_breadth}\n"
        f"direction = {definition.direction}\n"
        f"preprocessing = {','.join(definition.preprocessing)}\n"
        f"neutralization = {json.dumps(neutralization, ensure_ascii=False, sort_keys=True)}\n"
        f"tie_policy = {evaluation.tie_policy}\n"
        f"availability_fields = {','.join(evaluation.availability_fields)}\n"
        "missing_value_policy = drop\n"
        "benchmark =\n"
        "exact_horizon_policy = calendar_exact\n"
        "missing_horizon_policy = nan\n"
        f"objective_horizon = {definition.objective_horizon if definition.objective_horizon is not None else ''}\n"
        f"qualification_thresholds = {json.dumps(thresholds, ensure_ascii=False, sort_keys=True)}\n"
        f"qualification_comparison = {definition.qualification_comparison or 'strict'}\n"
    )


def _load_generated_definition(path: Path) -> FactorDefinition:
    factory, _, _ = load_factor_factory(str(path.resolve()), repo_root=path.parent)
    result = factory()
    if not isinstance(result, tuple) or len(result) != 2:
        raise TypeError("generated factor factory must return (FeatureGraph, FactorDefinition)")
    graph, definition = result
    if not isinstance(graph, FeatureGraph) or not isinstance(definition, FactorDefinition):
        raise TypeError("generated factor factory must return (FeatureGraph, FactorDefinition)")
    FeatureCompiler().compile(graph)
    if definition.primary not in {node.output for node in graph.nodes}:
        raise ValueError("FactorDefinition.primary is not a graph output")
    return definition


def _load_configured_factor(module: str, repo_root: Path):
    graph, path, definition = invoke_factor_factory(module, repo_root=repo_root)
    plan = FeatureCompiler().compile(graph)
    if definition.primary not in {node.output for node in graph.nodes}:
        raise ValueError("FactorDefinition.primary is not a graph output")
    config = load_factor_config(resolve_factor_config_path(path), expected_name=definition.name)
    if config.source_file != path.name:
        raise ValueError("config source_file does not match factor source")
    return graph, bind_factor_definition(definition, config), plan


def _normalize_overrides(overrides: Mapping[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(overrides) - {"periods", "direction", "horizons"}, key=str.casefold)
    if unknown:
        raise ValueError(f"unknown template overrides: {unknown}")
    normalized = dict(overrides)
    if "periods" in normalized:
        periods = normalized["periods"]
        if type(periods) is not int or periods <= 0:
            raise ValueError("periods must be a positive integer")
    if "direction" in normalized:
        direction = normalized["direction"]
        if type(direction) is not int or direction not in {-1, 1}:
            raise ValueError("direction must be -1 or 1")
    if "horizons" in normalized:
        horizons = normalized["horizons"]
        if not isinstance(horizons, (list, tuple)) or not horizons:
            raise ValueError("horizons must be a non-empty sequence of positive integers")
        if any(type(value) is not int or value <= 0 for value in horizons):
            raise ValueError("horizons must contain positive integers")
        normalized["horizons"] = tuple(sorted(set(horizons)))
    return normalized


def _render_template(source: str, output_name: str, overrides: Mapping[str, Any]) -> str:
    """Edit AST-selected expressions while preserving template comments and formatting."""
    tree = ast.parse(source)
    replacements: list[tuple[ast.AST, str]] = []
    assignments = {
        target.id: node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    if "FACTOR_NAME" in assignments:
        replacements.append((assignments["FACTOR_NAME"], json.dumps(output_name)))
    if "periods" in overrides:
        if "FACTOR_PERIODS" not in assignments:
            raise ValueError("template does not declare a FACTOR_PERIODS override")
        replacements.append((assignments["FACTOR_PERIODS"], repr(overrides["periods"])))

    definitions = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "FactorDefinition"
    ]
    if len(definitions) != 1:
        raise ValueError("template must declare exactly one FactorDefinition")
    keywords = {keyword.arg: keyword.value for keyword in definitions[0].keywords}
    if "name" not in keywords:
        raise ValueError("template FactorDefinition must declare name")
    if not isinstance(keywords["name"], ast.Name) or keywords["name"].id != "FACTOR_NAME":
        replacements.append((keywords["name"], json.dumps(output_name)))
    if "direction" in overrides:
        if "direction" not in keywords:
            raise ValueError("template FactorDefinition must declare direction to override it")
        replacements.append((keywords["direction"], repr(overrides["direction"])))
    if "horizons" in overrides:
        horizons = overrides["horizons"]
        evaluation = keywords.get("evaluation")
        if not isinstance(evaluation, ast.Call):
            raise ValueError("template must declare an evaluation spec to override horizons")
        evaluation_keywords = {keyword.arg: keyword.value for keyword in evaluation.keywords}
        if "horizons" not in evaluation_keywords:
            raise ValueError("template evaluation must declare horizons")
        replacements.append((evaluation_keywords["horizons"], repr(horizons)))
        if "label_tail" in keywords:
            replacements.append((keywords["label_tail"], repr(max(horizons))))
        objective = keywords.get("objective_horizon")
        if objective is not None and ast.literal_eval(objective) not in (*horizons, None):
            replacements.append((objective, repr(horizons[0])))

    # AST columns are UTF-8 byte offsets, including in templates with Chinese text.
    encoded = source.encode("utf-8")
    offsets = [0]
    for line in encoded.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    edits = [
        (
            offsets[node.lineno - 1] + node.col_offset,
            offsets[node.end_lineno - 1] + node.end_col_offset,
            replacement.encode("utf-8"),
        )
        for node, replacement in replacements
    ]
    for start, end, replacement in sorted(edits, reverse=True):
        encoded = encoded[:start] + replacement + encoded[end:]
    return encoded.decode("utf-8")


def list_templates(repo_root: Path) -> list[dict[str, Any]]:
    """List all available factor templates.

    Returns:
        List of template metadata dictionaries with name, path, family, and description.
    """
    templates_dir = repo_root / "factor_library" / "templates"
    if not templates_dir.exists():
        return []

    templates = []
    for path in sorted(templates_dir.glob("*.py"), key=lambda path: path.name.casefold()):
        if path.name.startswith("_") or path.name == "__init__.py":
            continue

        try:
            module = f"factor_library.templates.{path.stem}"
            definition = _load_generated_definition(path)

            templates.append({
                "name": path.stem,
                "path": str(path.relative_to(repo_root)),
                "module": module,
                "factor_name": definition.name,
                "family": definition.family,
                "title": definition.title,
                "hypothesis": definition.hypothesis,
                "direction": definition.direction,
                "horizons": list(definition.evaluation.horizons),
            })
        except Exception as exc:
            templates.append({
                "name": path.stem,
                "path": str(path.relative_to(repo_root)),
                "error": str(exc),
            })

    return templates


def scaffold_from_template(
    template_name: str,
    output_name: str,
    *,
    repo_root: Path,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a new factor module from a template.

    Args:
        template_name: Name of template (e.g., "momentum_template")
        output_name: Name for new factor (e.g., "my_momentum")
        repo_root: Repository root directory
        overrides: Optional parameter overrides (periods, direction, horizons, etc.)

    Returns:
        Dictionary with status, output_path, and generated source.
    """
    template_path = repo_root / "factor_library" / "templates" / f"{template_name}.py"
    if not _NAME_RE.fullmatch(str(output_name)):
        return {"status": "error", "message": "output_name must match [a-z][a-z0-9_]{0,79}"}
    if not _NAME_RE.fullmatch(str(template_name)):
        return {"status": "error", "message": "template_name must be a simple template name"}
    if not template_path.exists():
        return {"status": "error", "message": f"Template not found: {template_name}"}

    output_path = repo_root / "factor_library" / "generated" / f"{output_name}.py"
    config_path = output_path.with_suffix(".config.ini")
    for path in (output_path, config_path):
        if path.exists():
            return {"status": "error", "message": f"Output file already exists: {path}"}
    try:
        source = _render_template(
            template_path.read_text(encoding="utf-8"),
            output_name,
            _normalize_overrides(overrides or {}),
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".scaffold-", dir=output_path.parent) as temporary:
            staged_path = Path(temporary) / output_path.name
            staged_path.write_text(source, encoding="utf-8")
            check = check_factor_source(str(staged_path.resolve()), repo_root=repo_root)
            if not check.valid:
                raise ValueError("; ".join(check.diagnostics))
            definition = _load_generated_definition(staged_path)
            config_source = _definition_config(definition, output_name)
            staged_config = staged_path.with_suffix(".config.ini")
            staged_config.write_text(config_source, encoding="utf-8")
            config = load_factor_config(staged_config, expected_name=output_name)
            bind_factor_definition(definition, config)
        for init_path in (output_path.parent.parent / "__init__.py", output_path.parent / "__init__.py"):
            if not init_path.exists():
                init_path.write_text('"""Factor library package."""\n', encoding="utf-8")
        with output_path.open("x", encoding="utf-8") as output_file:
            output_file.write(source)
        try:
            with config_path.open("x", encoding="utf-8") as config_file:
                config_file.write(config_source)
        except OSError:
            output_path.unlink()
            raise
    except Exception as exc:
        return {"status": "error", "message": f"Failed to scaffold {template_name}: {exc}"}

    return {
        "status": "success",
        "output_path": str(output_path.relative_to(repo_root)),
        "config_path": str(config_path.relative_to(repo_root)),
        "module": f"factor_library.generated.{output_name}",
        "source_lines": len(source.splitlines()),
    }


def validate_factor_suite(
    modules: list[str],
    *,
    repo_root: Path,
) -> dict[str, Any]:
    """Validate multiple factor modules in batch.

    Args:
        modules: List of factor module names
        repo_root: Repository root directory

    Returns:
        Dictionary with overall status and per-module results.
    """
    results = []
    for module in modules:
        try:
            check = check_factor_source(module, repo_root=repo_root)

            if check.valid:
                # Try to load and invoke
                try:
                    _, definition, _ = _load_configured_factor(module, repo_root)
                    results.append({
                        "module": module,
                        "status": "valid",
                        "factor_name": definition.name,
                        "family": definition.family,
                        "horizons": list(definition.evaluation.horizons),
                    })
                except Exception as exc:
                    results.append({
                        "module": module,
                        "status": "load_error",
                        "error": str(exc),
                    })
            else:
                results.append({
                    "module": module,
                    "status": "invalid",
                    "diagnostics": list(check.diagnostics),
                })
        except Exception as exc:
            results.append({
                "module": module,
                "status": "error",
                "error": str(exc),
            })

    valid_count = sum(1 for r in results if r["status"] == "valid")

    return {
        "total": len(results),
        "valid": valid_count,
        "invalid": len(results) - valid_count,
        "results": results,
    }


def compare_factor_definitions(
    modules: list[str],
    *,
    repo_root: Path,
) -> dict[str, Any]:
    """Compare parameter settings across multiple factors.

    Useful for understanding differences between factor variants.
    """
    factors = []

    for module in modules:
        try:
            check = check_factor_source(module, repo_root=repo_root)
            if not check.valid:
                raise ValueError("; ".join(check.diagnostics))
            graph, definition, plan = _load_configured_factor(module, repo_root)
            factors.append({
                "module": module,
                "name": definition.name,
                "family": definition.family,
                "direction": definition.direction,
                "horizons": list(definition.evaluation.horizons),
                "quantiles": definition.evaluation.quantiles,
                "preprocessing": list(definition.preprocessing),
                "universe_prefixes": list(definition.universe_prefixes),
                "has_neutralization": bool(definition.neutralization),
                "exposure_count": len(definition.exposure_refs),
                "feature": definition.feature,
                "read_lookback": definition.read_lookback,
                "label_tail": definition.label_tail,
                "objective_horizon": definition.objective_horizon,
                "feature_graph_hash": plan.graph_hash,
                "node_parameters": {
                    node.node_id: _plain(node.params) for node in graph.canonical_topological_nodes()
                },
            })
        except Exception as exc:
            factors.append({
                "module": module,
                "error": str(exc),
            })

    # Find differences
    if len(factors) > 1:
        keys = [
            "direction", "horizons", "quantiles", "preprocessing", "universe_prefixes",
            "feature", "read_lookback", "label_tail", "objective_horizon", "node_parameters",
            "feature_graph_hash",
        ]
        differences = {}
        valid_factors = [factor for factor in factors if "name" in factor]
        unique_names = len({factor["name"] for factor in valid_factors}) == len(valid_factors)

        for key in keys:
            values = [f.get(key) for f in factors if key in f]
            if len(set(str(v) for v in values)) > 1:
                differences[key] = {
                    factor["name"] if unique_names else factor["module"]: factor.get(key)
                    for factor in valid_factors
                }
    else:
        differences = {}

    return {
        "factors": factors,
        "count": len(factors),
        "differences": differences,
    }


__all__ = [
    "AuthoringCheck",
    "check_factor_source",
    "compare_factor_definitions",
    "invoke_factor_factory",
    "list_templates",
    "load_factor_factory",
    "scaffold_from_template",
    "validate_factor_suite",
]
