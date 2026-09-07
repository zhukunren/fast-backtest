"""Enhanced factor authoring tools for researchers."""
from __future__ import annotations

import json
from collections.abc import Mapping
import importlib.util
from pathlib import Path
import re
from typing import Any

from .authoring import (
    AuthoringCheck,
    check_factor_source,
    invoke_factor_factory,
    load_factor_factory,
)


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


def _load_generated_definition(path: Path, module_name: str) -> Any:
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot create module spec for generated factor: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    factory = getattr(module, "FACTOR_FACTORY", None) or getattr(module, "build_factor", None)
    if not callable(factory):
        raise TypeError("generated factor must expose FACTOR_FACTORY or build_factor")
    result = factory()
    if not isinstance(result, tuple) or len(result) != 2:
        raise TypeError("generated factor factory must return (FeatureGraph, FactorDefinition)")
    return result[1]


def _fallback_config(output_name: str) -> str:
    """Keep scaffolding useful for syntax-only templates without a runtime factory."""
    return (
        "[factor]\n"
        f"name = {output_name}\n"
        f"title = {output_name}\n"
        "family = custom\n"
        f"source_file = {output_name}.py\n"
        "feature =\n"
        "universe_mode = static_snapshot\n"
        "universe_prefixes =\n"
        "universe_label = 静态股票快照\n"
        "read_lookback = 0\n"
        "label_tail = 1\n"
        "observation_time = close\n"
        "decision_time = next_open\n"
        "label_price = close\n"
        "horizons = 1\n"
        "quantiles = 5\n"
        "minimum_breadth = 2\n"
        "direction = 1\n"
        "preprocessing =\n"
        "neutralization =\n"
        "tie_policy = average_rank_stable_bucket\n"
        "availability_fields =\n"
        "missing_value_policy = drop\n"
        "benchmark =\n"
        "exact_horizon_policy = calendar_exact\n"
        "missing_horizon_policy = nan\n"
        "objective_horizon =\n"
        "qualification_thresholds = {}\n"
        "qualification_comparison = strict\n"
    )


def list_templates(repo_root: Path) -> list[dict[str, Any]]:
    """List all available factor templates.

    Returns:
        List of template metadata dictionaries with name, path, family, and description.
    """
    templates_dir = repo_root / "factor_library" / "templates"
    if not templates_dir.exists():
        return []

    templates = []
    for path in sorted(templates_dir.glob("*.py")):
        if path.name.startswith("_") or path.name == "__init__.py":
            continue

        try:
            module = f"factor_library.templates.{path.stem}"
            factory, _, imported = load_factor_factory(module, repo_root=repo_root)
            graph, definition = factory()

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
    if output_path.exists():
        return {"status": "error", "message": f"Output file already exists: {output_path}"}

    # Read template
    source = template_path.read_text(encoding="utf-8")

    # Apply basic overrides
    overrides = overrides or {}

    # Rename both constant-based and direct FactorDefinition declarations.
    source = re.sub(
        rf"(FACTOR_NAME\s*=\s*[\"']){re.escape(template_name)}([\"'])",
        rf"\g<1>{output_name}\g<2>",
        source,
    )
    source = re.sub(
        rf"(name\s*=\s*[\"']){re.escape(template_name)}([\"'])",
        rf"\g<1>{output_name}\g<2>",
        source,
    )

    # Apply parameter overrides if provided
    if "periods" in overrides:
        source = source.replace(
            'params={"periods": 20}',
            f'params={{"periods": {overrides["periods"]}}}'
        )

    if "direction" in overrides:
        source = source.replace(
            "direction=1,",
            f"direction={overrides['direction']},"
        )

    if "horizons" in overrides:
        horizons_str = ", ".join(str(h) for h in overrides["horizons"])
        source = source.replace(
            "horizons=(1, 5, 10, 20)",
            f"horizons=({horizons_str})"
        )

    # Ensure output directory exists
    output_path.parent.mkdir(parents=True, exist_ok=True)
    package_root = repo_root / "factor_library"
    package_root.mkdir(parents=True, exist_ok=True)
    for init_path in (package_root / "__init__.py", output_path.parent / "__init__.py"):
        if not init_path.exists():
            init_path.write_text("\"\"\"Factor library package.\"\"\"\n", encoding="utf-8")

    # Write new factor
    output_path.write_text(source, encoding="utf-8")
    config_path = output_path.with_suffix(".config.ini")

    try:
        definition = _load_generated_definition(
            output_path,
            f"_factor_generated_{output_name}",
        )
        config_path.write_text(_definition_config(definition, output_name), encoding="utf-8")
    except Exception:
        config_path.write_text(_fallback_config(output_name), encoding="utf-8")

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
                    _, _, definition = invoke_factor_factory(module, repo_root=repo_root)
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
            _, _, definition = invoke_factor_factory(module, repo_root=repo_root)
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
            })
        except Exception as exc:
            factors.append({
                "module": module,
                "error": str(exc),
            })

    # Find differences
    if len(factors) > 1:
        keys = ["direction", "horizons", "quantiles", "preprocessing", "universe_prefixes"]
        differences = {}

        for key in keys:
            values = [f.get(key) for f in factors if key in f]
            if len(set(str(v) for v in values)) > 1:
                differences[key] = {f["name"]: f.get(key) for f in factors if "name" in f}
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
