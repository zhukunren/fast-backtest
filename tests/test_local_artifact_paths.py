from __future__ import annotations

from pathlib import Path

import pytest

from core import local_artifact_paths as paths
from tests_support.pytest_temp import start_managed_run


pytestmark = pytest.mark.unit


def test_shared_roots_and_namespaces_are_versioned_and_configurable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = tmp_path / "cache"
    temporary = tmp_path / "temporary"
    logs = tmp_path / "logs"
    monkeypatch.setenv("JSHS_CACHE_ROOT", str(cache))
    monkeypatch.setenv("JSHS_TMP_ROOT", str(temporary))
    monkeypatch.setenv("JSHS_LOG_ROOT", str(logs))

    assert paths.cache_root() == cache.resolve()
    assert paths.temp_root() == temporary.resolve()
    assert paths.log_root() == logs.resolve()
    assert paths.operational_log_dir("web") == logs.resolve() / "web"
    assert paths.model_cache_dir("Qwen2.5/Coder", "rev-1") == (
        cache / "models" / "Qwen2.5--Coder" / "rev-1"
    )
    assert paths.document_tool_cache_dir("libreoffice", "26.2.5.2") == (
        cache / "document-tools" / "libreoffice" / "26.2.5.2"
    )
    assert paths.formal_worktree_root("run-1") == (
        temporary / "formal-worktrees" / "run-1"
    )
    assert paths.public_repo_workspace_root() == temporary / "public-repos"
    assert paths.comparison_workspace_root("compare-1") == (
        temporary / "comparisons" / "compare-1"
    )
    assert paths.performance_workspace_root("run-1") == (
        temporary / "perf-smoke" / "run-1"
    )
    assert paths.pytest_workspace_root() == temporary / "_pytest_tmp"
    assert paths.pytest_workspace_root("gate") == temporary / "_pytest_tmp" / "gate"


def test_default_cache_and_temp_roots_are_outside_repository() -> None:
    repository = paths.REPOSITORY_ROOT.resolve()
    for candidate in (paths.DEFAULT_CACHE_ROOT, paths.DEFAULT_TEMP_ROOT):
        with pytest.raises(ValueError):
            candidate.resolve().relative_to(repository)


def test_managed_run_accepts_explicit_external_base_root(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    external = tmp_path / "external" / "_pytest_tmp"
    repository.mkdir()

    run = start_managed_run(
        repository,
        base_root=external,
        strict_cleanup=True,
        token="f" * 12,
    )

    assert run.base == external.resolve()
    assert run.run_dir.parent == external.resolve()
    run.close()


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("model_revision", "../escape"),
        ("document_version", "../1"),
        ("temporary_name", "_hidden"),
        ("log_component", "../logs"),
    ],
)
def test_path_components_reject_unsafe_values(kind: str, value: str) -> None:
    with pytest.raises(ValueError):
        if kind == "model_revision":
            paths.model_cache_dir("model", value)
        elif kind == "document_version":
            paths.document_tool_cache_dir("tool", value)
        elif kind == "log_component":
            paths.operational_log_dir(value)
        else:
            paths.temporary_workspace_dir("comparisons", value)
