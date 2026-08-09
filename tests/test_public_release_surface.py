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

PUBLIC_VERSION = check_release_version.read_pyproject_version()
PUBLIC_DIST_INFO = f"jshs-{PUBLIC_VERSION}.dist-info"
PUBLIC_SDIST_ROOT = f"jshs-{PUBLIC_VERSION}"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )


def _commit_marker(repo: Path, value: str) -> None:
    (repo / "marker.txt").write_text(value, encoding="utf-8")
    _git(repo, "add", "marker.txt")
    _git(
        repo,
        "-c",
        "user.name=Release Test",
        "-c",
        "user.email=release-test@example.invalid",
        "commit",
        "-m",
        value,
    )


def _init_release_repo(repo: Path) -> None:
    repo.mkdir()
    _git(repo, "init")
    _commit_marker(repo, "first")


def _create_annotated_version_tag(repo: Path) -> str:
    tag = f"v{PUBLIC_VERSION}"
    _git(
        repo,
        "-c",
        "user.name=Release Test",
        "-c",
        "user.email=release-test@example.invalid",
        "tag",
        "-a",
        tag,
        "-m",
        "release test",
    )
    return tag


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
    public_readme = (target / "README.md").read_text(encoding="utf-8")
    assert public_readme.startswith("# JSHS\n")
    assert "JSHS Full Workspace" not in public_readme
    assert "python main.py" not in public_readme
    assert "python -m web" not in public_readme
    assert not (target / ".github" / "workflows" / "full-ci.yml").exists()
    forbidden = check_release_artifacts.INTERNAL_ROOTS - {"docs", "tests", "tools"}
    assert not ({path.name for path in target.iterdir()} & forbidden)
    assert not (target / "strategy_library").exists()
    assert not (target / "strategies").exists()
    assert not (target / "web" / "strategy_library").exists()
    for relative in (
        "projects",
        "docs/agent",
        "docs/architecture",
        "docs/validation",
    ):
        assert not (target / relative).exists(), relative
    for relative in (
        "docs/public/benchmark.md",
        "docs/public/faq.md",
        "docs/public/troubleshooting.md",
        "docs/public/public_repository.md",
        "docs/public/release_checklist.md",
        "docs/public/why_jshs.md",
    ):
        assert not (target / relative).exists(), relative


def test_public_package_keeps_optional_dependencies_out_of_base_install() -> None:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    base_deps = {dep.split(">", 1)[0].split("=", 1)[0].lower() for dep in project["dependencies"]}

    assert base_deps == {"numpy", "pandas"}
    assert {"plot", "db", "web", "dev"} <= set(project["optional-dependencies"])
    assert project["license"] == "MIT"
    assert project["license-files"] == ["LICENSE"]
    assert project["readme"] == "docs/public/package_readme.md"


def test_public_release_docs_reference_current_version() -> None:
    for relative in (
        "SECURITY.md",
        "CHANGELOG.md",
    ):
        assert PUBLIC_VERSION in (ROOT / relative).read_text(encoding="utf-8"), relative


def test_release_artifact_checker_accepts_expected_members() -> None:
    wheel_members = {
        *check_release_artifacts.REQUIRED_WHEEL_MEMBERS,
        f"{PUBLIC_DIST_INFO}/METADATA",
        f"{PUBLIC_DIST_INFO}/licenses/LICENSE",
        f"{PUBLIC_DIST_INFO}/WHEEL",
        f"{PUBLIC_DIST_INFO}/RECORD",
    }
    sdist_members = {f"{PUBLIC_SDIST_ROOT}/{member}" for member in check_release_artifacts.REQUIRED_SDIST_MEMBERS}

    assert check_release_artifacts.check_wheel_members(wheel_members) == []
    assert check_release_artifacts.check_sdist_members(sdist_members) == []


def test_sdist_contract_uses_public_readme_only() -> None:
    assert "docs/public/package_readme.md" in check_release_artifacts.REQUIRED_SDIST_MEMBERS
    assert "README.md" not in check_release_artifacts.REQUIRED_SDIST_MEMBERS
    assert check_release_artifacts.ALLOWED_SDIST_INTERNAL_MEMBERS == {
        "docs/public/package_readme.md"
    }

    members = {
        *check_release_artifacts.REQUIRED_SDIST_MEMBERS,
        "docs/full/internal.md",
    }
    assert any("internal roots" in failure for failure in check_release_artifacts.check_sdist_members(members))


def test_release_artifact_checker_rejects_internal_roots_and_base_optional_deps() -> None:
    wheel_members = {
        *check_release_artifacts.REQUIRED_WHEEL_MEMBERS,
        "backtest/portfolio_runner.py",
        f"{PUBLIC_DIST_INFO}/METADATA",
        f"{PUBLIC_DIST_INFO}/licenses/LICENSE",
    }
    sdist_members = {
        *(f"{PUBLIC_SDIST_ROOT}/{member}" for member in check_release_artifacts.REQUIRED_SDIST_MEMBERS),
        f"{PUBLIC_SDIST_ROOT}/strategies/templates/template.py",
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


def test_release_artifact_checker_rejects_unexpected_root_surface() -> None:
    wheel_members = {
        *check_release_artifacts.REQUIRED_WHEEL_MEMBERS,
        f"{PUBLIC_DIST_INFO}/METADATA",
        f"{PUBLIC_DIST_INFO}/licenses/LICENSE",
        "main.py",
    }
    sdist_members = {
        *(f"{PUBLIC_SDIST_ROOT}/{member}" for member in check_release_artifacts.REQUIRED_SDIST_MEMBERS),
        f"{PUBLIC_SDIST_ROOT}/.github/workflows/full-ci.yml",
        f"{PUBLIC_SDIST_ROOT}/AGENTS.md",
        f"{PUBLIC_SDIST_ROOT}/main.py",
    }

    wheel_failures = check_release_artifacts.check_wheel_members(wheel_members)
    sdist_failures = check_release_artifacts.check_sdist_members(sdist_members)

    assert any("unexpected members" in failure and "main.py" in failure for failure in wheel_failures)
    assert any("unexpected members" in failure and "AGENTS.md" in failure for failure in sdist_failures)
    assert any("unexpected members" in failure and "main.py" in failure for failure in sdist_failures)


def test_sdist_checker_does_not_drop_bare_root_member_during_prefix_normalization() -> None:
    members = {
        *(f"{PUBLIC_SDIST_ROOT}/{member}" for member in check_release_artifacts.REQUIRED_SDIST_MEMBERS),
        "leaked-root-secret.txt",
    }

    failures = check_release_artifacts.check_sdist_members(members)

    assert any("unexpected members" in failure and "leaked-root-secret.txt" in failure for failure in failures)


def test_public_hygiene_checker_rejects_secret_paths_and_credential_urls() -> None:
    suspicious_assignment = "api" + "_key = " + repr("abc123" * 3)
    private_path = str(ROOT / "output")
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


def test_release_version_cli_rejects_mismatched_environment_tag(monkeypatch, capsys) -> None:
    monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
    monkeypatch.setenv("GITHUB_REF_NAME", "v9.9.9")

    assert check_release_version.main(["--tag-from-env", "--quiet"]) == 1
    assert "does not match expected" in capsys.readouterr().out


def test_release_version_cli_requires_tag_name_in_tag_environment(monkeypatch, capsys) -> None:
    monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
    monkeypatch.delenv("GITHUB_REF_NAME", raising=False)

    assert check_release_version.main(["--tag-from-env", "--quiet"]) == 1
    assert "GITHUB_REF_NAME is required" in capsys.readouterr().out


def test_release_version_cli_rejects_conflicting_explicit_and_environment_tags(
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setenv("GITHUB_REF_TYPE", "tag")
    monkeypatch.setenv("GITHUB_REF_NAME", f"v{PUBLIC_VERSION}")

    result = check_release_version.main(["--tag", "v9.9.9", "--tag-from-env", "--quiet"])

    assert result == 1
    assert "does not match environment tag" in capsys.readouterr().out


def test_release_version_checker_accepts_annotated_tag_at_head(tmp_path: Path) -> None:
    repo = tmp_path / "release-repo"
    _init_release_repo(repo)
    tag = _create_annotated_version_tag(repo)

    failures = check_release_version.check_release_version(tag=tag, repo_root=repo)

    assert failures == []


def test_release_version_checker_rejects_tag_at_another_commit(tmp_path: Path) -> None:
    repo = tmp_path / "release-repo"
    _init_release_repo(repo)
    tag = _create_annotated_version_tag(repo)
    _commit_marker(repo, "second")

    failures = check_release_version.check_release_version(tag=tag, repo_root=repo)

    assert any("already exists" in failure and "bump the public version" in failure for failure in failures)


def test_release_version_checker_fails_closed_for_non_commit_tag(tmp_path: Path) -> None:
    repo = tmp_path / "release-repo"
    _init_release_repo(repo)
    blob = _git(repo, "hash-object", "-w", "marker.txt").stdout.strip()
    _git(repo, "tag", f"v{PUBLIC_VERSION}", blob)

    failures = check_release_version.check_release_version(repo_root=repo)

    assert any("exists but does not resolve to a commit" in failure for failure in failures)


def test_release_version_checker_allows_snapshot_without_git_metadata(tmp_path: Path) -> None:
    snapshot = tmp_path / "public-snapshot"
    snapshot.mkdir()

    assert check_release_version.check_version_tag_collision(PUBLIC_VERSION, repo_root=snapshot) == []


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
        "tests/test_public_documentation_contracts.py",
        "docs/public/README.md",
        "docs/public/package_readme.md",
        "docs/public/quickstart.md",
        "docs/public/strategy_guide.md",
        "docs/public/data_guide.md",
        "docs/public/data_licensing.md",
        "docs/public/api_reference.md",
        "docs/public/limitations.md",
    ):
        assert (ROOT / relative).is_file(), relative
