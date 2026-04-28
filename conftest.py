from __future__ import annotations

import os
import shutil
import stat
import subprocess
import time
import uuid
from pathlib import Path

import pytest

# All test temp dirs go here (already covered by .gitignore: _pytest_tmp*/)
_BASETEMP_ROOT_NAME = "_pytest_tmp"
_MAX_OLD_RUNS = 5


def _repo_fallback_temp_base(rootpath: Path) -> Path:
    return rootpath / f"{_BASETEMP_ROOT_NAME}_codex"


def _home_fallback_temp_base(rootpath: Path) -> Path:
    return Path.home() / ".codex" / "memories" / _BASETEMP_ROOT_NAME / rootpath.name


def _mkdir_via_cmd(path: Path) -> None:
    try:
        subprocess.run(
            ["cmd", "/c", "mkdir", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if path.exists():
            return
    except Exception:
        pass
    path.mkdir(parents=True, exist_ok=True)


def _resolve_temp_base(rootpath: Path) -> Path:
    candidates = [
        rootpath / _BASETEMP_ROOT_NAME,
        _repo_fallback_temp_base(rootpath),
        _home_fallback_temp_base(rootpath),
    ]
    for base in candidates:
        try:
            _mkdir_via_cmd(base)
            probe = base / f".write_probe_{uuid.uuid4().hex[:8]}"
            _mkdir_via_cmd(probe)
            _safe_rmtree(probe)
            return base
        except Exception:
            continue
    fallback = candidates[-1]
    _mkdir_via_cmd(fallback)
    return fallback


def _safe_rmtree(path: Path) -> None:
    def _on_error(func, fpath, _exc_info):
        try:
            os.chmod(fpath, stat.S_IWRITE)
            func(fpath)
        except Exception:
            pass

    shutil.rmtree(path, onerror=_on_error)


def _cleanup_old_runs(base: Path) -> None:
    """Keep only the most recent _MAX_OLD_RUNS run dirs, delete older ones."""
    if not base.exists():
        return
    run_dirs = sorted(
        [d for d in base.iterdir() if d.is_dir() and d.name.startswith("run_")],
        key=lambda d: d.stat().st_mtime,
        reverse=True,
    )
    for old in run_dirs[_MAX_OLD_RUNS:]:
        _safe_rmtree(old)


def pytest_configure(config) -> None:
    """Keep basetemp unique per run; auto-clean old runs."""
    try:
        base = _resolve_temp_base(Path(config.rootpath))
        _cleanup_old_runs(base)
        suffix = f"{int(time.time())}_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        run_dir = base / f"run_{suffix}"
        _mkdir_via_cmd(run_dir)
        config.option.basetemp = str(run_dir)
    except Exception:
        pass

    # Patch cleanup_dead_symlinks to avoid Windows ACL PermissionError
    try:
        import _pytest.pathlib as pl
    except Exception:
        return

    if getattr(pl, "_cleanup_dead_symlinks_patched", False):
        return

    orig = pl.cleanup_dead_symlinks

    def _safe_cleanup(root):
        try:
            return orig(root)
        except PermissionError:
            return None

    pl.cleanup_dead_symlinks = _safe_cleanup
    try:
        import _pytest.tmpdir as tmpdir
        tmpdir.cleanup_dead_symlinks = _safe_cleanup
    except Exception:
        pass
    pl._cleanup_dead_symlinks_patched = True


@pytest.fixture
def tmp_path(request):
    """Provide a tmp_path that avoids pytest's basetemp scanning on Windows ACL issues."""
    base = _resolve_temp_base(Path(request.config.rootpath))
    path = base / f"tmp_path_{uuid.uuid4().hex[:8]}"
    _mkdir_via_cmd(path)
    try:
        yield path
    finally:
        _safe_rmtree(path)
