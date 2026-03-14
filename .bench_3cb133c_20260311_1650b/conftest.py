from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest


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


def pytest_configure(config) -> None:
    """
    Keep basetemp unique per run and avoid Windows permission failures on cleanup.
    """
    try:
        base = Path(config.rootpath) / "_pytest_tmp"
        _mkdir_via_cmd(base)
        suffix = f"{int(time.time())}_{os.getpid()}_{uuid.uuid4().hex[:6]}"
        run_dir = base / f"run_{suffix}"
        _mkdir_via_cmd(run_dir)
        config.option.basetemp = str(run_dir)
    except Exception:
        pass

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
    """
    Provide a tmp_path that avoids pytest's basetemp scanning on Windows ACL issues.
    """
    base = Path(request.config.rootpath) / "_pytest_tmp_access"
    _mkdir_via_cmd(base)
    path = base / f"tmp_path_{uuid.uuid4().hex[:8]}"
    _mkdir_via_cmd(path)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
