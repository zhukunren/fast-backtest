"""Enhanced factor authoring tools for researchers."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .authoring import (
    AuthoringCheck,
    check_factor_source,
    invoke_factor_factory,
    load_factor_factory,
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
    if not template_path.exists():
        return {"status": "error", "message": f"Template not found: {template_name}"}

    output_path = repo_root / "factor_library" / "generated" / f"{output_name}.py"
    if output_path.exists():
        return {"status": "error", "message": f"Output file already exists: {output_path}"}

    # Read template
    source = template_path.read_text(encoding="utf-8")

    # Apply basic overrides
    overrides = overrides or {}

    # Replace FACTOR_NAME
    source = source.replace(
        f'FACTOR_NAME = "{template_name}"',
        f'FACTOR_NAME = "{output_name}"'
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

    # Write new factor
    output_path.write_text(source, encoding="utf-8")

    return {
        "status": "success",
        "output_path": str(output_path.relative_to(repo_root)),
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
