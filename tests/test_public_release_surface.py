from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_public_release_surface_audit_passes() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "audit_open_source.py"), "--quiet"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout == ""


def test_public_package_keeps_optional_dependencies_out_of_base_install() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    base_deps = {dep.split(">", 1)[0].split("=", 1)[0].lower() for dep in project["dependencies"]}

    assert base_deps == {"numpy", "pandas"}
    assert {"plot", "db", "web", "dev"} <= set(project["optional-dependencies"])
    assert project["license"] == "MIT"
    assert project["license-files"] == ["LICENSE"]


def test_public_package_version_matches_pyproject() -> None:
    sys.path.insert(0, str(ROOT / "src"))
    import jshs

    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert jshs.__version__ == data["project"]["version"]


def test_public_governance_files_exist() -> None:
    for relative in (
        "LICENSE",
        "SECURITY.md",
        "CONTRIBUTING.md",
        "CHANGELOG.md",
        "CODE_OF_CONDUCT.md",
        "ROADMAP.md",
        ".github/workflows/public-ci.yml",
        ".github/dependabot.yml",
    ):
        assert (ROOT / relative).is_file(), relative
