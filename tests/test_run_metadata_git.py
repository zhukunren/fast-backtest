from __future__ import annotations

import builtins
from dataclasses import replace
import os
from pathlib import Path
from unittest.mock import patch

from config import get_config
from core.run_metadata import _build_data_manifest, build_run_metadata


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
                strategy_module="strategy_library.builtin.breakout_20",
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
                strategy_module="strategy_library.builtin.breakout_20",
                strategy_meta=None,
            )

    assert meta["git"] is None


def test_build_run_metadata_uses_trusted_wrapper_git_when_local_collection_is_disabled():
    cfg = get_config(reload=True)
    injected = {
        "commit": "c" * 40,
        "branch": "paper/control-plane",
        "dirty": True,
    }

    with patch.dict(
        os.environ,
        {
            "RUN_META_GIT": "0",
            "CODEX_GIT_IDENTITY_JSON": __import__("json").dumps(injected),
        },
        clear=False,
    ):
        with patch("core.run_metadata._git_snapshot", side_effect=AssertionError("should not collect git")):
            meta = build_run_metadata(
                cfg,
                run_id="test_run",
                start_time="20240101",
                end_time="20241231",
                fast_pipeline=True,
                strategy_module="strategy_library.builtin.breakout_20",
                strategy_meta=None,
            )

    assert meta["git"]["commit"] == injected["commit"]
    assert meta["git"]["branch"] == injected["branch"]
    assert meta["git"]["dirty"] is True
    assert meta["git"]["source"] == "trusted_wrapper"


def test_build_run_metadata_uses_provided_git_snapshot_without_collecting_again():
    cfg = get_config(reload=True)
    fake_git = {
        "commit": "batch123",
        "branch": "main",
        "describe": "batch123",
        "dirty": True,
        "status": {"staged": 1, "unstaged": 2, "untracked": 3},
    }

    with patch("core.run_metadata._git_snapshot", side_effect=AssertionError("should not collect git")):
        meta = build_run_metadata(
            cfg,
            run_id="test_run",
            start_time="20240101",
            end_time="20241231",
            fast_pipeline=True,
            strategy_module="strategy_library.builtin.breakout_20",
            strategy_meta=None,
            git_snapshot=fake_git,
        )

    assert meta["git"] == fake_git


def test_build_run_metadata_accepts_explicit_none_git_snapshot():
    cfg = get_config(reload=True)

    with patch("core.run_metadata._git_snapshot", side_effect=AssertionError("should not collect git")):
        meta = build_run_metadata(
            cfg,
            run_id="test_run",
            start_time="20240101",
            end_time="20241231",
            fast_pipeline=True,
            strategy_module="strategy_library.builtin.breakout_20",
            strategy_meta=None,
            git_snapshot=None,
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
            strategy_module="strategy_library.builtin.breakout_20",
            strategy_meta=None,
        )

    assert "python" in meta["versions"]


def test_build_run_metadata_skips_data_manifest_by_default():
    cfg = get_config(reload=True)

    with patch.dict(os.environ, {"LOCAL_DATA_DIR": "/tmp/example"}, clear=False):
        with patch("core.run_metadata._build_data_manifest", side_effect=AssertionError("should not collect manifest")):
            meta = build_run_metadata(
                cfg,
                run_id="test_run",
                start_time="20240101",
                end_time="20241231",
                fast_pipeline=True,
                strategy_module="strategy_library.builtin.breakout_20",
                strategy_meta=None,
            )

    assert "data_manifest" not in meta


def test_build_run_metadata_collects_data_manifest_when_explicitly_enabled():
    cfg = get_config(reload=True)
    fake_manifest = {"source": "local", "prices_dir": {"file_count": 1}}

    with patch.dict(
        os.environ,
        {"LOCAL_DATA_DIR": "/tmp/example", "RUN_META_DATA_MANIFEST": "1"},
        clear=False,
    ):
        with patch("core.run_metadata._build_data_manifest", return_value=fake_manifest) as manifest_mock:
            meta = build_run_metadata(
                cfg,
                run_id="test_run",
                start_time="20240101",
                end_time="20241231",
                fast_pipeline=True,
                strategy_module="strategy_library.builtin.breakout_20",
                strategy_meta=None,
            )

    assert meta["data_manifest"] == fake_manifest
    manifest_mock.assert_called_once()


def test_data_manifest_collection_does_not_write_into_input_directory_by_default(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DATA_MANIFEST_WRITE", raising=False)

    manifest = _build_data_manifest()

    assert manifest is not None
    assert "manifest_path" not in manifest
    assert not (tmp_path / "manifest.json").exists()


def test_build_run_metadata_includes_price_l2_cache_manifest_when_enabled(tmp_path):
    cfg = get_config(reload=True)

    with patch.dict(
        os.environ,
        {
            "PRICE_L2_CACHE": "1",
            "PRICE_L2_CACHE_DIR": str(tmp_path / "l2"),
        },
        clear=False,
    ):
        meta = build_run_metadata(
            cfg,
            run_id="test_run",
            start_time="20240101",
            end_time="20241231",
            fast_pipeline=True,
            strategy_module="strategy_library.builtin.breakout_20",
            strategy_meta=None,
            git_snapshot=None,
        )

    assert meta["price_l2_cache"]["enabled"] is True
    assert meta["price_l2_cache"]["path"] == str((tmp_path / "l2").resolve())


def test_build_run_metadata_masks_sensitive_nested_config_values():
    cfg = get_config(reload=True)
    cfg = replace(
        cfg,
        mysql=replace(cfg.mysql, password="SECRET_DB_PW"),
        tushare=replace(cfg.tushare, token="SECRET_TS_TOKEN"),
    )

    meta = build_run_metadata(
        cfg,
        run_id="test_run",
        start_time="20240101",
        end_time="20241231",
        fast_pipeline=True,
        strategy_module="strategy_library.builtin.breakout_20",
        strategy_meta=None,
    )

    assert meta["config"]["mysql"]["password"] == "<set>"
    assert meta["config"]["tushare"]["token"] == "<set>"
