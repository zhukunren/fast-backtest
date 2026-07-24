from __future__ import annotations

import logging
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests_support.pytest_logging import close_file_handlers_under
from tests_support import pytest_temp
from tests_support.pytest_temp import (
    ORPHAN_MARKER_GRACE_SECONDS,
    PytestTempCleanupError,
    cleanup_stale_entries,
    is_ci_environment,
    is_safe_cleanup_target,
    start_managed_run,
)


FIXED_NOW = datetime(2026, 7, 24, 12, 0, tzinfo=timezone.utc)


def _age(path: Path, seconds: float) -> None:
    timestamp = FIXED_NOW.timestamp() - seconds
    os.utime(path, (timestamp, timestamp))


def _legacy_run(base: Path, *, pid: int = 1234, token: str = "abcdef") -> Path:
    path = base / f"run_1700000000_{pid}_{token}"
    path.mkdir()
    return path


def _make_directory_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
        return
    except OSError as symlink_error:
        if os.name != "nt":
            pytest.skip(f"directory symlinks unavailable: {symlink_error}")
    completed = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        pytest.skip(f"directory links unavailable: {completed.stderr.strip()}")


def _current_run_name(*, pid: int, run_id: str) -> str:
    timestamp = FIXED_NOW.strftime("%Y%m%dT%H%M%S%fZ")
    return f"run_{timestamp}_{pid}_{run_id}"


def test_active_run_is_preserved_while_another_run_starts(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    first = start_managed_run(
        root,
        strict_cleanup=True,
        now=FIXED_NOW,
        pid=101,
        token="a" * 12,
    )
    second = start_managed_run(
        root,
        strict_cleanup=True,
        now=FIXED_NOW,
        pid=202,
        token="b" * 12,
    )

    assert first.run_dir.is_dir()
    assert second.run_dir.is_dir()
    assert first.run_dir != second.run_dir

    second.close()
    first.close()


def test_unlocked_stale_run_and_marker_are_removed(tmp_path: Path) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    stale = _legacy_run(base)
    marker = base / f".{stale.name}.active"
    marker.write_text("stale", encoding="utf-8")

    removed = cleanup_stale_entries(base, strict=True, now=FIXED_NOW.timestamp())

    assert removed == [stale]
    assert not stale.exists()
    assert not marker.exists()


def test_unlocked_current_run_and_marker_are_removed(tmp_path: Path) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    stale = base / _current_run_name(pid=4321, run_id="abcdef012345")
    stale.mkdir()
    marker = base / f".{stale.name}.active"
    marker.write_text("stale", encoding="utf-8")

    removed = cleanup_stale_entries(base, strict=True, now=FIXED_NOW.timestamp())

    assert removed == [stale]
    assert not stale.exists()
    assert not marker.exists()


def test_orphan_marker_grace_preserves_recent_and_locked_markers(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    locked_run = start_managed_run(
        root,
        strict_cleanup=True,
        now=FIXED_NOW,
        pid=303,
        token="c" * 12,
    )
    locked_run.run_dir.rmdir()
    _age(locked_run.marker_path, ORPHAN_MARKER_GRACE_SECONDS + 1)

    recent_marker = locked_run.base / (
        f".{_current_run_name(pid=404, run_id='d' * 12)}.active"
    )
    recent_marker.write_text("starting", encoding="utf-8")
    _age(recent_marker, ORPHAN_MARKER_GRACE_SECONDS - 1)

    stale_marker = locked_run.base / (
        f".{_current_run_name(pid=505, run_id='e' * 12)}.active"
    )
    stale_marker.write_text("stale", encoding="utf-8")
    _age(stale_marker, ORPHAN_MARKER_GRACE_SECONDS + 1)

    cleanup_stale_entries(
        locked_run.base,
        strict=True,
        now=FIXED_NOW.timestamp(),
    )

    assert recent_marker.exists()
    assert locked_run.marker_path.exists()
    assert not stale_marker.exists()
    locked_run.close()


def test_recent_unmarked_legacy_entries_are_preserved(tmp_path: Path) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    run_dir = _legacy_run(base)
    legacy_tmp = base / "tmp_path_1234abcd"
    legacy_tmp.mkdir()
    _age(run_dir, 60)
    _age(legacy_tmp, 60)

    removed = cleanup_stale_entries(
        base,
        strict=True,
        now=FIXED_NOW.timestamp(),
        legacy_grace_seconds=120,
    )

    assert removed == []
    assert run_dir.exists()
    assert legacy_tmp.exists()


def test_stale_legacy_tmp_path_is_removed(tmp_path: Path) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    stale = base / "tmp_path_1234abcd"
    stale.mkdir()
    _age(stale, 121)

    removed = cleanup_stale_entries(
        base,
        strict=True,
        now=FIXED_NOW.timestamp(),
        legacy_grace_seconds=120,
    )

    assert removed == [stale]
    assert not stale.exists()


def test_invalid_and_nested_paths_are_not_cleanup_targets(tmp_path: Path) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    malformed = base / "run_not_owned"
    malformed.mkdir()
    nested = base / "nested" / "tmp_path_1234abcd"
    nested.mkdir(parents=True)
    outside = tmp_path / "tmp_path_deadbeef"
    outside.mkdir()

    cleanup_stale_entries(
        base,
        strict=True,
        now=FIXED_NOW.timestamp(),
        legacy_grace_seconds=0,
    )

    assert malformed.exists()
    assert nested.exists()
    assert outside.exists()
    assert not is_safe_cleanup_target(base, malformed)
    assert not is_safe_cleanup_target(base, nested)
    assert not is_safe_cleanup_target(base, outside)


def test_reparse_cleanup_target_is_rejected_when_supported(tmp_path: Path) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    candidate = base / "tmp_path_deadbeef"
    _make_directory_link(candidate, outside)

    cleanup_stale_entries(
        base,
        strict=True,
        now=FIXED_NOW.timestamp(),
        legacy_grace_seconds=0,
    )

    assert candidate.exists()
    assert outside.exists()
    assert not is_safe_cleanup_target(base, candidate)


def test_reparse_temp_root_is_rejected_when_supported(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    base = root / "_pytest_tmp"
    _make_directory_link(base, outside)

    with pytest.raises(OSError, match="unsafe pytest temp root"):
        start_managed_run(root, strict_cleanup=True)

    assert outside.exists()


def test_local_delete_failure_warns_with_absolute_path(tmp_path: Path) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    stale = _legacy_run(base)
    _age(stale, 121)
    messages: list[str] = []

    cleanup_stale_entries(
        base,
        strict=False,
        now=FIXED_NOW.timestamp(),
        legacy_grace_seconds=120,
        remove_tree=lambda _path: (_ for _ in ()).throw(PermissionError("denied")),
        warning_sink=messages.append,
    )

    assert len(messages) == 1
    assert str(stale.absolute()) in messages[0]
    assert "PermissionError: denied" in messages[0]


def test_ci_delete_failure_raises_with_absolute_path(tmp_path: Path) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    stale = _legacy_run(base)
    _age(stale, 121)

    with pytest.raises(PytestTempCleanupError, match="denied") as exc_info:
        cleanup_stale_entries(
            base,
            strict=True,
            now=FIXED_NOW.timestamp(),
            legacy_grace_seconds=120,
            remove_tree=lambda _path: (_ for _ in ()).throw(PermissionError("denied")),
        )

    assert str(stale.absolute()) in str(exc_info.value)


def test_cleanup_inspection_failure_warns_with_absolute_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    stale = _legacy_run(base)
    original_lstat = Path.lstat
    messages: list[str] = []

    def _lstat_with_denial(path: Path):
        if path == stale:
            raise PermissionError("inspection denied")
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", _lstat_with_denial)
    cleanup_stale_entries(
        base,
        strict=False,
        warning_sink=messages.append,
    )

    assert stale.exists()
    assert len(messages) == 1
    assert str(stale.absolute()) in messages[0]
    assert "inspection denied" in messages[0]


@pytest.mark.parametrize(
    ("value", "expected"),
    [("true", True), ("1", True), ("false", False), ("0", False), ("", False)],
)
def test_ci_environment_detection(value: str, expected: bool) -> None:
    assert is_ci_environment({"CI": value}) is expected


def test_managed_run_close_failure_is_strict_in_ci_mode(tmp_path: Path) -> None:
    run = start_managed_run(
        tmp_path,
        strict_cleanup=True,
        now=FIXED_NOW,
        token="c" * 12,
    )

    with pytest.raises(PytestTempCleanupError) as exc_info:
        run.close(
            remove_tree=lambda _path: (_ for _ in ()).throw(PermissionError("busy"))
        )

    assert str(run.run_dir.absolute()) in str(exc_info.value)
    assert run.marker_path.exists()


def test_managed_run_close_failure_warns_locally(tmp_path: Path) -> None:
    run = start_managed_run(
        tmp_path,
        strict_cleanup=False,
        now=FIXED_NOW,
        token="d" * 12,
    )
    messages: list[str] = []

    run.close(
        remove_tree=lambda _path: (_ for _ in ()).throw(PermissionError("busy")),
        warning_sink=messages.append,
    )

    assert len(messages) == 1
    assert str(run.run_dir.absolute()) in messages[0]


def test_ci_environment_makes_startup_cleanup_strict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = tmp_path / "_pytest_tmp"
    base.mkdir()
    stale = _legacy_run(base)
    _age(stale, 48 * 60 * 60)
    monkeypatch.setenv("CI", "true")

    with pytest.raises(PytestTempCleanupError):
        start_managed_run(
            tmp_path,
            now=FIXED_NOW,
            remove_tree=lambda _path: (_ for _ in ()).throw(PermissionError("denied")),
        )


def test_default_temp_root_never_uses_home(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _forbid_home() -> Path:
        raise AssertionError("Path.home must not be consulted")

    monkeypatch.setattr(Path, "home", _forbid_home)
    run = start_managed_run(
        tmp_path,
        strict_cleanup=True,
        now=FIXED_NOW,
        token="e" * 12,
    )

    assert run.base == tmp_path / "_pytest_tmp"
    run.close()


def test_managed_logging_cleanup_preserves_external_handler(tmp_path: Path) -> None:
    managed_root = tmp_path / "managed"
    managed_root.mkdir()
    managed_log = managed_root / "managed.log"
    external_log = tmp_path / "external.log"
    logger = logging.getLogger(f"wp02-{os.getpid()}-{id(tmp_path)}")
    logger.propagate = False
    managed_handler = logging.FileHandler(managed_log, encoding="utf-8")
    external_handler = logging.FileHandler(external_log, encoding="utf-8")
    logger.addHandler(managed_handler)
    logger.addHandler(external_handler)

    try:
        closed = close_file_handlers_under(managed_root)

        assert closed == (managed_log.resolve(),)
        assert managed_handler not in logger.handlers
        assert external_handler in logger.handlers
        logger.warning("external handler remains usable")
        external_handler.flush()
        assert "external handler remains usable" in external_log.read_text(encoding="utf-8")
    finally:
        for handler in (managed_handler, external_handler):
            if handler in logger.handlers:
                logger.removeHandler(handler)
            handler.close()


def test_managed_logging_cleanup_closes_detached_handler(tmp_path: Path) -> None:
    managed_root = tmp_path / "managed"
    managed_root.mkdir()
    managed_log = managed_root / "detached.log"
    external_log = tmp_path / "external.log"
    logger = logging.getLogger(f"wp02-detached-{os.getpid()}-{id(tmp_path)}")
    logger.propagate = False
    managed_handler = logging.FileHandler(managed_log, encoding="utf-8")
    external_handler = logging.FileHandler(external_log, encoding="utf-8")
    logger.addHandler(managed_handler)
    logger.addHandler(external_handler)
    logger.removeHandler(managed_handler)

    try:
        closed = close_file_handlers_under(managed_root)

        assert closed == (managed_log.resolve(),)
        assert managed_handler.stream is None
        assert external_handler in logger.handlers
        logger.warning("external handler remains usable")
        external_handler.flush()
        assert "external handler remains usable" in external_log.read_text(
            encoding="utf-8"
        )
    finally:
        for handler in (managed_handler, external_handler):
            if handler in logger.handlers:
                logger.removeHandler(handler)
            handler.close()


def test_remove_retry_never_chmods_nested_reparse_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_dir = tmp_path / "run_20260724T120000000000Z_1_abcdef012345"
    run_dir.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    nested_link = run_dir / "nested"
    _make_directory_link(nested_link, outside)
    chmod_calls: list[Path] = []

    def _failed_rmtree(_path: Path, *, onerror) -> None:
        error = PermissionError("link removal denied")
        onerror(os.unlink, str(nested_link), (PermissionError, error, None))

    monkeypatch.setattr(pytest_temp.shutil, "rmtree", _failed_rmtree)
    monkeypatch.setattr(pytest_temp.time, "sleep", lambda _delay: None)
    monkeypatch.setattr(
        pytest_temp.os,
        "chmod",
        lambda path, _mode: chmod_calls.append(Path(path)),
    )

    with pytest.raises(OSError, match="link removal denied"):
        pytest_temp._remove_tree(run_dir)

    assert chmod_calls == []
    assert outside.is_dir()
