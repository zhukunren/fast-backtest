from __future__ import annotations

import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_public_package_readme_is_standalone() -> None:
    package_readme = (ROOT / "docs" / "public" / "package_readme.md").read_text(
        encoding="utf-8"
    )

    assert package_readme.startswith("# JSHS\n")
    assert "JSHS Full Workspace" not in package_readme
    assert "python main.py" not in package_readme
    assert "python -m web" not in package_readme
    assert "docs/public/README.md" not in package_readme


def test_public_metadata_and_index_point_to_package_readme() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    public_index = (ROOT / "docs" / "public" / "README.md").read_text(encoding="utf-8")

    assert project["readme"] == "docs/public/package_readme.md"
    assert "package_readme.md" in public_index


def test_exported_repository_uses_package_readme_as_root() -> None:
    if (ROOT / "backtest").exists():
        return

    root_readme = (ROOT / "README.md").read_text(encoding="utf-8")
    package_readme = (ROOT / "docs" / "public" / "package_readme.md").read_text(
        encoding="utf-8"
    )
    assert root_readme == package_readme
