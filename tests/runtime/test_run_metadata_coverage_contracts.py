from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import core.runtime.metadata as run_metadata

pytestmark = pytest.mark.unit


def test_run_metadata_environment_and_file_helpers_cover_fail_closed_paths(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MYSQL_PASSWORD", "secret")
    monkeypatch.setenv("VISIBLE", "value")
    snapshot = run_metadata._safe_env_snapshot(["MYSQL_PASSWORD", "VISIBLE", "MISSING"])
    assert snapshot == {"MYSQL_PASSWORD": "<set>", "VISIBLE": "value"}
    assert run_metadata._truthy(None) is True
    assert run_metadata._truthy(None, default=False) is False
    assert run_metadata._truthy("0") is False
    assert run_metadata._truthy("yes") is True

    row_file = tmp_path / "rows.csv"
    row_file.write_text("a,b\n1,2\n", encoding="utf-8")
    assert run_metadata._hash_file(row_file, max_bytes=1000)
    assert run_metadata._count_rows(row_file, max_bytes=1000) == 1
    assert run_metadata._hash_file(row_file, max_bytes=0) is None
    assert run_metadata._count_rows(row_file, max_bytes=0) is None
    assert run_metadata._hash_file(tmp_path / "missing", max_bytes=1000) is None
    assert run_metadata._count_rows(tmp_path / "missing", max_bytes=1000) is None

    assert run_metadata._file_stats(tmp_path / "missing", hash_max_bytes=100, rows_max_bytes=100)["exists"] is False
    stats = run_metadata._file_stats(row_file, hash_max_bytes=100, rows_max_bytes=100)
    assert stats["exists"] is True and stats["rows"] == 1
    assert run_metadata._dir_stats(tmp_path / "missing")["exists"] is False
    directory = tmp_path / "directory"
    directory.mkdir()
    (directory / "child.txt").write_text("child", encoding="utf-8")
    (directory / "nested").mkdir()
    assert run_metadata._dir_stats(directory)["file_count"] == 1

    def _broken_listdir(path: Path):
        raise OSError("denied")

    monkeypatch.setattr(run_metadata.os, "listdir", _broken_listdir)
    assert "error" in run_metadata._dir_stats(directory)


def test_run_metadata_level_manifest_cache_and_snapshot_helpers(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("RUN_META_LEVEL", "lite")
    assert run_metadata._run_meta_level() == "minimal"
    monkeypatch.setenv("RUN_META_LEVEL", "audit")
    assert run_metadata._run_meta_level() == "full"
    monkeypatch.setenv("RUN_META_LEVEL", "other")
    assert run_metadata._run_meta_level() == "standard"

    monkeypatch.delenv("RUN_META_DATA_MANIFEST", raising=False)
    assert run_metadata._should_collect_data_manifest(level="full") is True
    monkeypatch.setenv("RUN_META_DATA_MANIFEST", "0")
    assert run_metadata._should_collect_data_manifest(level="full") is False
    monkeypatch.setenv("RUN_META_DATA_MANIFEST", "1")
    assert run_metadata._should_collect_data_manifest(level="standard") is True

    assert run_metadata._snapshot_value(Path("x")) == "x"
    assert run_metadata._snapshot_value((Path("x"),)) == ["x"]
    masked = run_metadata._mask_sensitive_config_values({"password": "x", "nested": {"token": "y"}})
    assert masked == {"password": "<set>", "nested": {"token": "<set>"}}
    assert run_metadata._distribution_version("") is None
    assert run_metadata._distribution_version("package-that-does-not-exist") is None

    plain = SimpleNamespace(panel=SimpleNamespace())
    assert run_metadata._pit_snapshot_is_configured(plain) is False
    monkeypatch.setenv("PIT_SNAPSHOT_ID", "snapshot-1")
    assert run_metadata._pit_snapshot_is_configured(plain) is True
    assert run_metadata._run_git(tmp_path, ["status", "--definitely-invalid"]) is None
    assert run_metadata._git_snapshot(tmp_path / "missing") is None
