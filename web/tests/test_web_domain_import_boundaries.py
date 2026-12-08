from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _imports(path: Path) -> tuple[str, ...]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
            if node.level == 0:
                imports.extend(f"{node.module}.{alias.name}" for alias in node.names)
    return tuple(imports)


def test_factor_domain_does_not_import_strategy_library_or_strategy_web_owners() -> None:
    forbidden = ("strategy_library", "strategies", "web.domains.library", "web.library_", "web.strategy_admin")
    for path in sorted((ROOT / "web" / "domains" / "factors").glob("*.py"), key=lambda item: item.name.casefold()):
        imports = _imports(path)
        assert not [name for name in imports if name.startswith(forbidden)], path


def test_strategy_library_projections_do_not_import_catalog_or_mutation_owners() -> None:
    forbidden = (
        "web.library_benchmark",
        "web.library_catalog",
        "web.library_cache_publication",
        "web.library_curves",
        "web.library_queue",
        "web.library_runtime",
        "web.library_summary_views",
        "web.server",
        "web.strategy_admin",
        "web.strategy_routes",
        "web.task_",
    )
    for path in sorted((ROOT / "web" / "domains" / "library").glob("*.py"), key=lambda item: item.name.casefold()):
        assert not [name for name in _imports(path) if name.startswith(forbidden)], path


def test_legacy_library_imports_resolve_to_the_read_domain() -> None:
    from web import library_catalog_entry, library_catalog_views, library_curves, library_summary_views
    from web.domains.library import catalog_entry, catalog_views, results, summary_views

    for legacy, owner in (
        (library_catalog_entry, catalog_entry),
        (library_catalog_views, catalog_views),
        (library_curves, results),
        (library_summary_views, summary_views),
    ):
        for name in legacy.__all__:
            assert getattr(legacy, name) is getattr(owner, name)


def test_cache_publication_uses_the_benchmark_owner_directly() -> None:
    imports = _imports(ROOT / "web" / "library_cache_publication.py")
    assert "web.library_benchmark" in imports
    assert not any(name.startswith(("web.library_curves", "web.domains.library.results")) for name in imports)


def test_shared_web_primitives_do_not_import_factor_or_strategy_domains() -> None:
    forbidden = ("factor_runtime", "strategies", "strategy_library", "web.domains")
    for path in sorted((ROOT / "web" / "shared").glob("*.py"), key=lambda item: item.name.casefold()):
        imports = _imports(path)
        assert not [name for name in imports if name.startswith(forbidden)], path


def test_factor_web_import_does_not_load_factor_execution() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
import web.domains.factors
for name in sys.modules:
    assert name.split('.')[0] not in {'factor_runtime', 'factor_library', 'quant_runtime'}, name
""",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
