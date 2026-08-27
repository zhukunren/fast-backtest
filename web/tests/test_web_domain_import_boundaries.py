from __future__ import annotations

import ast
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
    return tuple(imports)


def test_factor_domain_does_not_import_strategy_library_or_strategy_web_owners() -> None:
    forbidden = ("strategy_library", "strategies", "web.library_", "web.strategy_admin")
    for path in sorted((ROOT / "web" / "domains" / "factors").glob("*.py"), key=lambda item: item.name.casefold()):
        imports = _imports(path)
        assert not [name for name in imports if name.startswith(forbidden)], path


def test_shared_web_primitives_do_not_import_factor_or_strategy_domains() -> None:
    forbidden = ("factor_runtime", "strategies", "strategy_library", "web.domains")
    for path in sorted((ROOT / "web" / "shared").glob("*.py"), key=lambda item: item.name.casefold()):
        imports = _imports(path)
        assert not [name for name in imports if name.startswith(forbidden)], path
