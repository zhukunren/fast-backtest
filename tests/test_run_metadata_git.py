from __future__ import annotations

import builtins
import os
from unittest.mock import patch

from config import get_config
from core.run_metadata import build_run_metadata


def test_build_run_metadata_includes_git_even_when_run_quiet_enabled():
    cfg = get_config(reload=True)
    fake_git = {
        "commit": "abc123",
        "branch": "main",
        "describe": "abc123",
        "dirty": False,
        "status": {"staged": 0, "unstaged": 0, "untracked": 0},
    }

    with patch.dict(os.environ, {"RUN_QUIET": "1"}, clear=False):
        with patch("core.run_metadata._git_snapshot", return_value=fake_git) as git_mock:
            meta = build_run_metadata(
                cfg,
                run_id="test_run",
                start_time="20240101",
                end_time="20241231",
                fast_pipeline=True,
                strategy_module="strategies.builtin.breakout_20",
                strategy_meta=None,
            )

    assert meta["git"] == fake_git
    git_mock.assert_called_once()


def test_build_run_metadata_respects_explicit_run_meta_git_disable():
    cfg = get_config(reload=True)

    with patch.dict(os.environ, {"RUN_QUIET": "1", "RUN_META_GIT": "0"}, clear=False):
        with patch("core.run_metadata._git_snapshot", side_effect=AssertionError("should not collect git")):
            meta = build_run_metadata(
                cfg,
                run_id="test_run",
                start_time="20240101",
                end_time="20241231",
                fast_pipeline=True,
                strategy_module="strategies.builtin.breakout_20",
                strategy_meta=None,
            )

    assert meta["git"] is None


def test_build_run_metadata_does_not_import_joblib_for_version_snapshot():
    cfg = get_config(reload=True)
    original_import = builtins.__import__

    def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if str(name) == "joblib" or str(name).startswith("joblib."):
            raise AssertionError("should not import joblib while building run metadata")
        return original_import(name, globals, locals, fromlist, level)

    with patch("builtins.__import__", side_effect=_guarded_import):
        meta = build_run_metadata(
            cfg,
            run_id="test_run",
            start_time="20240101",
            end_time="20241231",
            fast_pipeline=True,
            strategy_module="strategies.builtin.breakout_20",
            strategy_meta=None,
        )

    assert "python" in meta["versions"]
