from __future__ import annotations

import importlib.util
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK_RELEASE_ARTIFACTS = ROOT / "tools" / "check_release_artifacts.py"
spec = importlib.util.spec_from_file_location("check_release_artifacts", CHECK_RELEASE_ARTIFACTS)
assert spec is not None
assert spec.loader is not None
check_release_artifacts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_release_artifacts)

AUDIT_PUBLIC_HYGIENE = ROOT / "tools" / "audit_public_hygiene.py"
hygiene_spec = importlib.util.spec_from_file_location("audit_public_hygiene", AUDIT_PUBLIC_HYGIENE)
assert hygiene_spec is not None
assert hygiene_spec.loader is not None
audit_public_hygiene = importlib.util.module_from_spec(hygiene_spec)
hygiene_spec.loader.exec_module(audit_public_hygiene)

CHECK_RELEASE_VERSION = ROOT / "tools" / "check_release_version.py"
version_spec = importlib.util.spec_from_file_location("check_release_version", CHECK_RELEASE_VERSION)
assert version_spec is not None
assert version_spec.loader is not None
check_release_version = importlib.util.module_from_spec(version_spec)
version_spec.loader.exec_module(check_release_version)


def test_public_release_surface_audit_passes() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "audit_open_source.py"), "--quiet"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout == ""


def test_public_hygiene_audit_passes() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "audit_public_hygiene.py"), "--quiet"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout == ""


def test_public_sample_data_audit_passes() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "audit_sample_data.py"), "--quiet"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout == ""


def test_release_version_check_passes() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "check_release_version.py"), "--quiet"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout == ""


def test_public_repo_export_contains_only_public_surface(tmp_path: Path) -> None:
    target = tmp_path / "public_repo"
    completed = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "export_public_repo.py"), "--target", str(target), "--quiet"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout == ""
    assert (target / "README.md").is_file()
    assert (target / "src" / "jshs" / "__init__.py").is_file()
    assert (target / "examples" / "quickstart.py").is_file()
    assert not (target / ".github" / "workflows" / "full-ci.yml").exists()
    forbidden = check_release_artifacts.INTERNAL_ROOTS - {"docs", "tests", "tools"}
    assert not ({path.name for path in target.iterdir()} & forbidden)


def test_public_package_keeps_optional_dependencies_out_of_base_install() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    base_deps = {dep.split(">", 1)[0].split("=", 1)[0].lower() for dep in project["dependencies"]}

    assert base_deps == {"numpy", "pandas"}
    assert {"plot", "db", "web", "dev"} <= set(project["optional-dependencies"])
    assert project["license"] == "MIT"
    assert project["license-files"] == ["LICENSE"]


def test_release_artifact_checker_accepts_expected_members() -> None:
    wheel_members = {
        *check_release_artifacts.REQUIRED_WHEEL_MEMBERS,
        "jshs-0.1.0a0.dist-info/METADATA",
        "jshs-0.1.0a0.dist-info/licenses/LICENSE",
        "jshs-0.1.0a0.dist-info/WHEEL",
        "jshs-0.1.0a0.dist-info/RECORD",
    }
    sdist_members = {f"jshs-0.1.0a0/{member}" for member in check_release_artifacts.REQUIRED_SDIST_MEMBERS}

    assert check_release_artifacts.check_wheel_members(wheel_members) == []
    assert check_release_artifacts.check_sdist_members(sdist_members) == []


def test_release_artifact_checker_rejects_internal_roots_and_base_optional_deps() -> None:
    wheel_members = {
        *check_release_artifacts.REQUIRED_WHEEL_MEMBERS,
        "backtest/portfolio_runner.py",
        "jshs-0.1.0a0.dist-info/METADATA",
        "jshs-0.1.0a0.dist-info/licenses/LICENSE",
    }
    sdist_members = {
        *(f"jshs-0.1.0a0/{member}" for member in check_release_artifacts.REQUIRED_SDIST_MEMBERS),
        "jshs-0.1.0a0/strategies/templates/template.py",
    }
    metadata = "\n".join(
        [
            "Metadata-Version: 2.4",
            "Name: jshs",
            "Requires-Dist: numpy>=1.24",
            "Requires-Dist: flask>=2.3",
            "Requires-Dist: sqlalchemy>=2.0; extra == 'db'",
        ]
    )

    assert any("internal roots" in failure for failure in check_release_artifacts.check_wheel_members(wheel_members))
    assert any("internal roots" in failure for failure in check_release_artifacts.check_sdist_members(sdist_members))
    assert any("optional dependencies" in failure for failure in check_release_artifacts.check_wheel_metadata(metadata))


def test_public_hygiene_checker_rejects_secret_paths_and_credential_urls() -> None:
    suspicious_assignment = "api" + "_key = " + repr("abc123" * 3)
    private_path = "D:" + "\\项目\\急速回测_重构版\\output"
    credential_url = "mysql://" + "user:password" + "@example.test/db"
    text = "\n".join(
        [
            suspicious_assignment,
            f"cache_dir = {private_path!r}",
            f"db = {credential_url!r}",
        ]
    )
    failures = audit_public_hygiene.check_text(text, "sample.txt")

    assert any("generic secret assignment" in failure for failure in failures)
    assert any("repository absolute path" in failure for failure in failures)
    assert any("database url with credentials" in failure for failure in failures)


def test_release_version_checker_rejects_mismatched_tag() -> None:
    assert check_release_version.read_pyproject_version() == check_release_version.read_package_version()
    failures = check_release_version.check_release_version(tag="v9.9.9")

    assert any("does not match expected" in failure for failure in failures)


def test_public_release_workflow_excludes_internal_cutover_tags() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release-artifacts.yml").read_text(encoding="utf-8")

    assert '- "v*"' not in workflow
    assert '- "v[0-9]+.[0-9]+.[0-9]+*"' in workflow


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
        ".github/workflows/release-artifacts.yml",
        ".github/dependabot.yml",
        "tools/audit_public_hygiene.py",
        "tools/audit_sample_data.py",
        "tools/benchmark_public_api.py",
        "tools/check_release_version.py",
        "tools/check_release_artifacts.py",
        "tools/export_public_repo.py",
        "tools/smoke_public_snapshot.py",
        "tools/smoke_remote_install.py",
        "tests/test_public_benchmark_tool.py",
        "docs/public/benchmark.md",
        "docs/public/public_repository.md",
    ):
        assert (ROOT / relative).is_file(), relative
