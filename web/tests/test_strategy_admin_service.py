from __future__ import annotations

import io
import zipfile

import pytest
from werkzeug.datastructures import FileStorage

import web.strategy_admin_service as strategy_admin_service
from web.maintenance_service import MaintenanceRequestError


SAFE_STRATEGY = b'''\
import pandas as pd
from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}

def _compute_features(panel: pd.DataFrame) -> pd.DataFrame:
    return panel.copy()

def _compute_signals(panel: pd.DataFrame):
    out = panel.copy()
    out["score"] = 1.0
    buy_cond = out["close"].notna().fillna(False)
    sell_cond = out["close"].isna().fillna(False)
    return buy_cond, sell_cond, out

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_signals)
'''


def _upload(filename: str, data: bytes) -> FileStorage:
    return FileStorage(stream=io.BytesIO(data), filename=filename)


@pytest.fixture
def admin_paths(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    monkeypatch.setattr(strategy_admin_service, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(strategy_admin_service, "_UPLOAD_TEMP_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(strategy_admin_service, "_DELETED_ROOT", tmp_path / "deleted")
    monkeypatch.setattr(strategy_admin_service, "log_event", lambda *args, **kwargs: None)
    return library_root, tmp_path / "deleted"


def test_install_python_strategy_is_visible_and_delete_is_recoverable(admin_paths):
    library_root, deleted_root = admin_paths

    installed = strategy_admin_service.install_uploaded_strategy(
        _upload("local_alpha.py", SAFE_STRATEGY),
        {
            "strategy_name": "local_alpha",
            "title": "Local Alpha",
            "summary": "local development",
            "start_time": "2024-01-01",
            "end_time": "2026-07-24",
        },
    )

    strategy_dir = library_root / "local_alpha"
    assert installed["name"] == "local_alpha"
    assert installed["source_file"] == "strategy.py"
    assert (strategy_dir / "strategy.py").is_file()
    config_text = (strategy_dir / "config.ini").read_text(encoding="utf-8")
    assert "module = strategy.py" in config_text
    assert "start_time = 20240101" in config_text

    deleted = strategy_admin_service.delete_strategy("local_alpha")

    assert deleted["deleted"] is True
    assert deleted["recoverable"] is True
    assert not strategy_dir.exists()
    assert (deleted_root / deleted["archive_id"] / "strategy.py").is_file()


def test_overwrite_archives_previous_strategy(admin_paths):
    library_root, deleted_root = admin_paths
    form = {"strategy_name": "local_alpha", "title": "Local Alpha"}
    strategy_admin_service.install_uploaded_strategy(_upload("alpha.py", SAFE_STRATEGY), form)

    updated_source = SAFE_STRATEGY.replace(b'1.0', b'2.0')
    installed = strategy_admin_service.install_uploaded_strategy(
        _upload("alpha.py", updated_source),
        {**form, "overwrite": "1"},
    )

    assert installed["overwritten"] is True
    assert installed["archive_id"]
    assert (deleted_root / installed["archive_id"] / "strategy.py").is_file()
    assert b'2.0' in (library_root / "local_alpha" / "strategy.py").read_bytes()


def test_zip_upload_rejects_parent_directory_path(admin_paths):
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("../evil.py", SAFE_STRATEGY)
    payload.seek(0)

    with pytest.raises(MaintenanceRequestError, match="非法路径"):
        strategy_admin_service.install_uploaded_strategy(
            FileStorage(stream=payload, filename="bad.zip"),
            {"strategy_name": "bad"},
        )


def test_upload_rejects_unsafe_strategy_source(admin_paths):
    unsafe = b"import os\n\ndef build_panel_features(panel):\n    return panel.copy()\n\ndef build_panel_signals(panel):\n    return panel.copy()\n"

    with pytest.raises(MaintenanceRequestError, match="unsafe_import"):
        strategy_admin_service.install_uploaded_strategy(
            _upload("unsafe.py", unsafe),
            {"strategy_name": "unsafe"},
        )


def test_upload_rejects_strategy_module_dependencies(admin_paths):
    dependent_source = (
        b"from strategy_library.generated import another_strategy\n" + SAFE_STRATEGY
    )

    with pytest.raises(MaintenanceRequestError, match="策略必须自包含"):
        strategy_admin_service.install_uploaded_strategy(
            _upload("dependent.py", dependent_source),
            {"strategy_name": "dependent"},
        )


def test_upload_rejects_project_shared_strategy_logic(admin_paths):
    dependent_source = b"from web.library_metadata import LIBRARY_ROOT\n" + SAFE_STRATEGY

    with pytest.raises(MaintenanceRequestError, match="策略必须自包含"):
        strategy_admin_service.install_uploaded_strategy(
            _upload("dependent.py", dependent_source),
            {"strategy_name": "dependent"},
        )


def test_upload_rejects_dynamic_strategy_loading(admin_paths):
    dependent_source = b"from importlib import import_module\n" + SAFE_STRATEGY

    with pytest.raises(MaintenanceRequestError, match="策略源码校验失败"):
        strategy_admin_service.install_uploaded_strategy(
            _upload("dependent.py", dependent_source),
            {"strategy_name": "dependent"},
        )
