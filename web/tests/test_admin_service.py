from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pytest
from werkzeug.datastructures import FileStorage

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import web.admin_service as admin_service
from web.admin_service import AdminRequestError


def _upload(filename: str, data: bytes) -> FileStorage:
    return FileStorage(stream=io.BytesIO(data), filename=filename)


def test_install_single_python_strategy_generates_config_and_delete(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    monkeypatch.setattr(admin_service, "LIBRARY_ROOT", library_root)

    source = b"STRATEGY_META = {'sort_spec': ['-score']}\n"
    result = admin_service.install_uploaded_strategy(
        _upload("demo.py", source),
        {
            "strategy_name": "demo_upload",
            "title": "Demo Upload",
            "start_time": "2024-01-01",
            "end_time": "2024-12-31",
        },
    )

    strategy_dir = library_root / "demo_upload"
    assert result["name"] == "demo_upload"
    assert result["module"] == "strategy.py"
    assert result["source_file"] == "strategy.py"
    assert (strategy_dir / "strategy.py").read_text(encoding="utf-8") == source.decode("utf-8")
    config_text = (strategy_dir / "config.ini").read_text(encoding="utf-8")
    assert "module = strategy.py" in config_text
    assert "start_time = 20240101" in config_text
    assert "end_time = 20241231" in config_text

    deleted = admin_service.delete_strategy("demo_upload")

    assert deleted == {"name": "demo_upload", "deleted": True}
    assert not strategy_dir.exists()


def test_install_zip_rejects_parent_directory_paths(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    monkeypatch.setattr(admin_service, "LIBRARY_ROOT", library_root)
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("../evil.py", "STRATEGY_META = {}\n")
    payload.seek(0)

    with pytest.raises(AdminRequestError, match="上级目录"):
        admin_service.install_uploaded_strategy(
            FileStorage(stream=payload, filename="bad.zip"),
            {"strategy_name": "bad"},
        )

    assert not (library_root / "bad").exists()
