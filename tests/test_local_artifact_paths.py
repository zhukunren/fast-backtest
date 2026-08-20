from __future__ import annotations

from pathlib import Path

import pytest

from core import local_artifact_paths as paths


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
