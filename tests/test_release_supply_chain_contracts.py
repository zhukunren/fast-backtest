from __future__ import annotations

import stat
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

from tools import audit_frontend_dependencies
from tools import audit_full_release
from tools import check_release_artifacts
from tools import check_release_version
from tools import export_public_repo

ROOT = Path(__file__).resolve().parents[1]


def _valid_wheel_members() -> list[str]:
    dist_info = check_release_artifacts.EXPECTED_DIST_INFO_ROOT
    return [
        *sorted(check_release_artifacts.REQUIRED_WHEEL_MEMBERS),
        f"{dist_info}/METADATA",
        f"{dist_info}/licenses/LICENSE",
        f"{dist_info}/WHEEL",
        f"{dist_info}/RECORD",
    ]


def _valid_sdist_members() -> list[str]:
    root = check_release_artifacts.EXPECTED_SDIST_ROOT
    return [
        f"{root}/{member}"
        for member in sorted(check_release_artifacts.REQUIRED_SDIST_MEMBERS)
    ]


def test_public_export_contains_every_workflow_dependency(tmp_path: Path) -> None:
    target = tmp_path / "public"

    assert export_public_repo.export_public_repo(target=target) == []

    for relative in (
        "constraints-ci.txt",
        "python-dependency-audit-policy.json",
        "tools/audit_ci_constraints.py",
        "tools/audit_python_dependencies.py",
        "tools/release_artifact_metadata.py",
        "tests/test_public_documentation_contracts.py",
    ):
        assert (target / relative).is_file(), relative
    for workflow_name in ("public-ci.yml", "release-artifacts.yml"):
        workflow = (target / ".github" / "workflows" / workflow_name).read_text(
            encoding="utf-8"
        )
        assert "tests/test_public_documentation_contracts.py" in workflow
        assert "tests/test_documentation_contracts.py" not in workflow
    dependabot = (target / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    assert dependabot == export_public_repo.PUBLIC_DEPENDABOT_CONFIG
    assert "/projects/engine_v2" not in dependabot
    assert "/projects/engine_v3" not in dependabot
    assert "/web/frontend" not in dependabot


def test_release_workflow_requires_a_tag_even_for_manual_dispatch() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release-artifacts.yml").read_text(
        encoding="utf-8"
    )

    assert "--tag-from-env --require-tag-env" in workflow


def test_release_workflow_does_not_treat_governance_tags_as_package_releases() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release-artifacts.yml").read_text(
        encoding="utf-8"
    )

    assert '- "v[0-9]*.[0-9]*.[0-9]*"' in workflow
    assert '- "v*"' not in workflow


def test_release_auditors_derive_the_repository_path_at_runtime() -> None:
    for relative in ("tools/audit_full_release.py", "tools/audit_public_hygiene.py"):
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert "REPOSITORY_ABSOLUTE_PATH = str(ROOT.resolve())" in source


def test_release_version_tag_environment_fails_closed_on_branch(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GITHUB_REF_TYPE", "branch")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")

    assert check_release_version.main(["--tag-from-env", "--require-tag-env", "--quiet"]) == 1
    assert "must be 'tag'" in capsys.readouterr().out


@pytest.mark.parametrize("kind", ("wheel", "sdist"))
def test_artifact_member_contract_rejects_duplicate_file_names(kind: str) -> None:
    if kind == "wheel":
        members = _valid_wheel_members()
        members.append("jshs/backtest.py")
        failures = check_release_artifacts.check_wheel_members(members)
    else:
        members = _valid_sdist_members()
        members.append(f"{check_release_artifacts.EXPECTED_SDIST_ROOT}/src/jshs/backtest.py")
        failures = check_release_artifacts.check_sdist_members(members)

    assert any("duplicate members" in failure for failure in failures)


def test_wheel_member_contract_binds_dist_info_to_public_version() -> None:
    members = [
        *sorted(check_release_artifacts.REQUIRED_WHEEL_MEMBERS),
        "jshs-9.9.9.dist-info/METADATA",
        "jshs-9.9.9.dist-info/licenses/LICENSE",
    ]

    failures = check_release_artifacts.check_wheel_members(members)

    assert any("unexpected members" in failure for failure in failures)


def test_sdist_member_contract_binds_archive_root_to_public_version() -> None:
    members = [member.replace(
        check_release_artifacts.EXPECTED_SDIST_ROOT,
        "jshs-9.9.9",
        1,
    ) for member in _valid_sdist_members()]

    failures = check_release_artifacts.check_sdist_members(members)

    assert any("must use root" in failure for failure in failures)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("jshs-9.9.9-py3-none-any.whl", "artifact version"),
        ("other-0.1.0.tar.gz", "artifact distribution"),
    ],
)
def test_artifact_filename_is_bound_to_project_metadata(filename: str, expected: str) -> None:
    failures = check_release_artifacts.check_artifact_filename(Path(filename))

    assert any(expected in failure for failure in failures)


def test_wheel_metadata_rejects_forged_name_and_version() -> None:
    metadata = "\n".join(
        (
            "Metadata-Version: 2.4",
            "Name: other",
            "Version: 9.9.9",
            "Requires-Python: >=3.11",
        )
    )

    failures = check_release_artifacts.check_wheel_metadata(metadata)

    assert any("METADATA Name" in failure for failure in failures)
    assert any("METADATA Version" in failure for failure in failures)


@pytest.mark.parametrize("member_type", (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE))
def test_sdist_inspection_rejects_links_and_special_members(
    tmp_path: Path,
    member_type: bytes,
) -> None:
    path = tmp_path / f"jshs-{check_release_version.read_pyproject_version()}.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo(f"{check_release_artifacts.EXPECTED_SDIST_ROOT}/special")
        member.type = member_type
        member.linkname = "src/jshs/__init__.py"
        archive.addfile(member)

    failures = check_release_artifacts.inspect_sdist(path)

    assert any("links or special members" in failure for failure in failures)


def test_wheel_inspection_rejects_symbolic_links(tmp_path: Path) -> None:
    path = tmp_path / f"jshs-{check_release_version.read_pyproject_version()}-py3-none-any.whl"
    link = zipfile.ZipInfo("jshs/link.py")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(link, "backtest.py")

    failures = check_release_artifacts.inspect_wheel(path)

    assert any("symbolic links" in failure for failure in failures)


@pytest.mark.parametrize("kind", ("wheel", "sdist"))
def test_archive_inspection_rejects_unsafe_directory_entries(
    tmp_path: Path,
    kind: str,
) -> None:
    if kind == "wheel":
        path = tmp_path / f"jshs-{check_release_version.read_pyproject_version()}-py3-none-any.whl"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("../escape/", b"")
        failures = check_release_artifacts.inspect_wheel(path)
    else:
        path = tmp_path / f"jshs-{check_release_version.read_pyproject_version()}.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            directory = tarfile.TarInfo("../escape/")
            directory.type = tarfile.DIRTYPE
            archive.addfile(directory)
        failures = check_release_artifacts.inspect_sdist(path)

    assert any("unsafe member paths" in failure for failure in failures)


def test_artifact_directory_requires_exactly_one_wheel_and_sdist(tmp_path: Path) -> None:
    (tmp_path / "jshs-0.1.0-py3-none-any.whl").touch()

    _artifacts, failures = check_release_artifacts.resolve_artifacts([str(tmp_path)])

    assert any("exactly one jshs sdist" in failure for failure in failures)


@pytest.mark.parametrize("entry_kind", ("file", "directory", "symlink"))
def test_artifact_directory_rejects_every_unreviewed_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entry_kind: str,
) -> None:
    version = check_release_version.read_pyproject_version()
    (tmp_path / f"jshs-{version}-py3-none-any.whl").touch()
    (tmp_path / f"jshs-{version}.tar.gz").touch()
    extra = tmp_path / "payload"
    if entry_kind == "directory":
        extra.mkdir()
    else:
        extra.touch()
    if entry_kind == "symlink":
        original_is_symlink = Path.is_symlink

        def fake_is_symlink(path: Path) -> bool:
            return path == extra or original_is_symlink(path)

        monkeypatch.setattr(Path, "is_symlink", fake_is_symlink)

    _artifacts, failures = check_release_artifacts.resolve_artifacts([str(tmp_path)])

    assert any("unexpected entries" in failure and "payload" in failure for failure in failures)


def test_frontend_policy_cannot_raise_the_zero_vulnerability_budget() -> None:
    maximums = dict.fromkeys(audit_frontend_dependencies.SEVERITIES, 0)
    maximums["high"] = 1
    policy = {
        "schema_version": 1,
        "scopes": {
            scope: {"maximum_vulnerabilities": dict(maximums)}
            for scope in ("all", "production")
        },
    }
    reports = {
        scope: {"counts": dict.fromkeys(audit_frontend_dependencies.SEVERITIES, 0)}
        for scope in ("all", "production")
    }

    with pytest.raises(audit_frontend_dependencies.DependencyAuditError, match="exactly zero"):
        audit_frontend_dependencies.evaluate_policy(reports, policy)


def test_full_release_audit_fails_closed_when_git_inspection_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / ".git").mkdir()

    def fail_git(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise OSError("git unavailable")

    monkeypatch.setattr(audit_full_release.subprocess, "run", fail_git)

    failures = audit_full_release.check_tracked_build_artifacts(tmp_path)

    assert failures == ["could not inspect tracked build artifacts: OSError: git unavailable"]
