from __future__ import annotations

import hashlib
import json
import os
import runpy
import subprocess
import tomllib
from pathlib import Path

import pytest

import tools.audit_full_public_surface as public_audit
import tools.export_full_repo as public_export


def _run_isolated_git(command: list[str], *, cwd: Path) -> None:
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    subprocess.run(command, cwd=cwd, env=env, check=True)


def test_full_public_include_policy_excludes_private_boundaries() -> None:
    assert not public_export._include("projects/private/notes.md")
    assert not public_export._include("config/config.local.ini")
    assert not public_export._include("tools/benchmark_v1_panel_native.py")
    assert not public_export._include("tools/paper_experiments/replay.py")
    assert not public_export._include("tools/v1_d4_protocol.py")
    assert not public_export._include("tools/updata_data.py")
    assert not public_export._include("tools/benchmarks/v1_panel_native/spec.json")
    assert not public_export._include("web/strategy_library/private_candidate/strategy.py")
    assert public_audit._is_forbidden("web/strategy_library/private_candidate/strategy.py")
    assert public_audit._is_forbidden("strategy_library/published/public_offline_smoke/strategy.py")
    assert public_audit._is_forbidden("strategy_library/published/private_candidate/config.ini")
    assert not public_audit._is_forbidden("strategy_library/published/public_offline_smoke/config.ini")
    assert public_export._include("web/server.py")
    assert public_export._include("web/frontend/package-lock.json")
    assert public_export._include("src/quant_runtime/planning/compiler.py")
    assert public_export._include("tools/codex_strategy.py")
    assert public_export._include("factor_runtime/evaluator.py")
    assert public_export._include("factor_library/generated/__init__.py")
    assert public_export._include("factor_library/templates/momentum_template.py")
    for relative in (
        "projects/factor_research/__main__.py",
        "projects/factor_research/src/factor_library/templates/momentum_template.config.ini",
        "projects/factor_research/src/factor_runtime/evaluator.py",
    ):
        assert public_export._include(relative)
        assert not public_audit._is_forbidden(relative)
    for relative in (
        "projects/factor_research/workloads/private/factor.py",
        "projects/factor_research/src/factor_runtime/run.json",
        "projects/paper_q2_study/__main__.py",
    ):
        assert not public_export._include(relative)
        assert public_audit._is_forbidden(relative)
    assert not public_export._include("factor_library/generated/private_candidate.py")
    assert not public_export._include("factor_library/generated/private_candidate.config.ini")
    assert public_audit._is_forbidden("factor_library/generated/private_candidate.py")
    assert not public_audit._is_forbidden("factor_library/generated/__init__.py")


def test_committed_file_bytes_ignore_dirty_worktree(tmp_path: Path, monkeypatch) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    files = {"tracked.txt": b"committed\n", "含 空格.bin": b"\x00\xff\r\nbinary\n", "empty.txt": b""}
    for name, contents in sorted(files.items(), key=lambda item: item[0].casefold()):
        (repository / name).write_bytes(contents)

    for command in (
        ["git", "init", "-q"],
        ["git", "add", "--all"],
        [
            "git",
            "-c",
            "user.name=Public Export Test",
            "-c",
            "user.email=public-export-test@example.invalid",
            "commit",
            "-qm",
            "add tracked file",
        ],
    ):
        _run_isolated_git(command, cwd=repository)
    (repository / "tracked.txt").write_text("dirty working copy\n", encoding="utf-8")
    (repository / "含 空格.bin").unlink()

    monkeypatch.setattr(public_export, "ROOT", repository)

    assert public_export._committed_paths() == sorted(files, key=str.casefold)
    assert public_export._committed_file_bytes("tracked.txt") == b"committed\n"
    assert public_export._committed_files([*sorted(files, key=str.casefold), "missing.txt"]) == {
        **files,
        "missing.txt": None,
    }


@pytest.mark.parametrize("output", [b"", b"abc blob 9\nshort", b"abc tree 0\n\n", b"abc blob 0\n\nextra"])
def test_incomplete_blob_batch_falls_back_without_exporting_partial_bytes(monkeypatch, output: bytes) -> None:
    monkeypatch.setattr(
        public_export, "run_git", lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, stdout=output)
    )
    monkeypatch.setattr(public_export, "_committed_file_bytes", lambda path: {"one.py": b"complete\n"}.get(path))

    assert public_export._committed_files(["one.py", "missing.py"]) == {"one.py": b"complete\n", "missing.py": None}


def test_failed_blob_batch_uses_single_file_reads(monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise OSError("git unavailable")

    monkeypatch.setattr(public_export, "run_git", fail)

    assert public_export._committed_files(["missing.py"]) == {"missing.py": None}


def test_blob_batch_handles_line_break_paths_separately(monkeypatch) -> None:
    monkeypatch.setattr(public_export, "_committed_file_bytes", lambda path: path.encode())

    assert public_export._committed_files(["with\nnewline", "with\rcarriage"]) == {
        "with\nnewline": b"with\nnewline",
        "with\rcarriage": b"with\rcarriage",
    }


def test_full_public_export_is_redacted_and_manifested(tmp_path: Path) -> None:
    target = tmp_path / "full_public_repo"

    failures = public_export.export_full_repo(target=target)

    assert failures == []
    assert public_audit.audit(target) == []
    assert not (target / "research").exists()
    for family in ("generated", "validated"):
        package = target / "strategy_library" / family
        exports = runpy.run_path(str(package / "__init__.py"))["__all__"]
        assert all((package / f"{name}.py").is_file() for name in exports)
    assert (target / "README_CN.md").read_text(encoding="utf-8").startswith("# JSHS V1\n")
    assert not (target / "config" / "config.local.ini").exists()
    assert not (target / "libreoffice1.cab").exists()
    assert (target / "tools" / "codex_strategy.py").is_file()
    assert (target / "tools" / "update_panel_online.py").is_file()
    assert (target / "tools" / "data_quality_audit.py").is_file()
    assert (target / "strategies" / "templates" / "README.md").is_file()

    config_text = (target / "config" / "config.ini").read_text(encoding="utf-8")
    assert "token_env = TUSHARE_TOKEN" in config_text
    assert any(line.strip() == "token =" for line in config_text.splitlines())

    web_config = target / "strategy_library/published/public_offline_smoke" / "config.ini"
    assert "module = strategy_library.builtin.offline_smoke" in web_config.read_text(encoding="utf-8")
    assert not web_config.with_name("strategy.py").exists()
    strategy_path = target / "strategy_library/builtin/offline_smoke.py"
    assert strategy_path.is_file()
    description = json.loads((web_config.parent / "strategy_description.json").read_text(encoding="utf-8"))
    assert description["schema_version"] == 2
    assert description["authoring"]["method"] == "llm_source_review"
    assert description["source"] == {
        "file": "strategy_library/builtin/offline_smoke.py",
        "sha256": hashlib.sha256(strategy_path.read_bytes()).hexdigest(),
    }

    project = tomllib.loads((target / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["name"] == "jshs-v1"
    assert project["project"]["readme"] == "README.md"
    assert "scripts" not in project["project"]
    setuptools = project["tool"]["setuptools"]
    source_roots = {key: target / path for key, path in setuptools.get("package-dir", {}).items()}
    for package in setuptools["packages"]:
        parts = package.split(".")
        package_dir = source_roots.get("", target)
        for depth, part in enumerate(parts, 1):
            package_dir = source_roots.get(".".join(parts[:depth]), package_dir / part)
        assert package_dir.is_dir(), f"missing declared package: {package}"

    release_manifest = json.loads((target / "FULL_PUBLIC_RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
    assert release_manifest["source_commit"]
    assert isinstance(release_manifest["source_worktree_dirty"], bool)
    untracked_inputs = release_manifest["untracked_release_inputs"]
    assert release_manifest["generated_from_tracked_files"] is (not bool(untracked_inputs))
    assert all("node_modules/" not in item["path"] for item in release_manifest["files"])
