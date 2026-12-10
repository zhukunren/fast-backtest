from __future__ import annotations

import hashlib
import io
import json
import os
import zipfile
from pathlib import Path

import pytest

from tools._support.strategies import strategy_publish_package as package
from web.tests.test_strategy_admin_service import SAFE_STRATEGY, _description_manifest

pytestmark = pytest.mark.unit


def make_strategy_directory(tmp_path):
    directory = tmp_path / "local_alpha"
    directory.mkdir()
    (directory / "strategy.py").write_bytes(SAFE_STRATEGY)
    (directory / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    (directory / "strategy_description.json").write_text(
        json.dumps(_description_manifest(SAFE_STRATEGY), ensure_ascii=False), encoding="utf-8"
    )
    return directory


@pytest.fixture
def strategy_directory(tmp_path):
    return make_strategy_directory(tmp_path)


def test_package_is_deterministic_and_excludes_machine_files(strategy_directory):
    (strategy_directory / ".env").write_text("private settings", encoding="utf-8")
    (strategy_directory / "unused_helper.py").write_text("not valid Python", encoding="utf-8")
    (strategy_directory / "web_cache").mkdir()
    (strategy_directory / "web_cache/results.json").write_text("old results", encoding="utf-8")
    originals = {path.name: path.read_bytes() for path in sorted(strategy_directory.glob("*.*"), key=str)}
    first = package.build_strategy_upload(strategy_directory)
    os.utime(strategy_directory / "strategy.py", (1_700_000_000, 1_700_000_000))
    second = package.build_strategy_upload(strategy_directory)
    assert first.content == second.content
    assert first.name == "local_alpha"
    assert first.source_sha256 == hashlib.sha256(SAFE_STRATEGY).hexdigest()
    assert first.summary()["sha256"] == hashlib.sha256(first.content).hexdigest()
    with zipfile.ZipFile(io.BytesIO(first.content)) as archive:
        assert archive.namelist() == ["config.ini", "strategy.py", "strategy_description.json"]
        assert archive.read("strategy.py") == SAFE_STRATEGY
        assert all(info.date_time == (1980, 1, 1, 0, 0, 0) for info in archive.infolist())
    assert all((strategy_directory / name).read_bytes() == content for name, content in originals.items())


def test_validation_uses_the_exact_snapshot_that_will_be_uploaded(strategy_directory, monkeypatch):
    original_validate = package.validate_strategy_package

    def validate(snapshot, source):
        (strategy_directory / "strategy.py").write_bytes(SAFE_STRATEGY + b"\nCHANGED = True\n")
        return original_validate(snapshot, source)

    monkeypatch.setattr(package, "validate_strategy_package", validate)
    upload = package.build_strategy_upload(strategy_directory)
    with zipfile.ZipFile(io.BytesIO(upload.content)) as archive:
        assert archive.read("strategy.py") == SAFE_STRATEGY
        manifest = json.loads(archive.read("strategy_description.json"))
        assert manifest["source"]["sha256"] == hashlib.sha256(archive.read("strategy.py")).hexdigest()


def test_nested_module_keeps_a_portable_source_binding(strategy_directory):
    nested = strategy_directory / "src/alpha.py"
    nested.parent.mkdir()
    (strategy_directory / "strategy.py").rename(nested)
    (strategy_directory / "config.ini").write_text("[strategy]\nmodule = src/alpha.py\n", encoding="utf-8")
    manifest = _description_manifest(SAFE_STRATEGY)
    manifest["source"]["file"] = "src/alpha.py"
    (strategy_directory / "strategy_description.json").write_text(json.dumps(manifest), encoding="utf-8")
    upload = package.build_strategy_upload(strategy_directory, name="remote_alpha")
    with zipfile.ZipFile(io.BytesIO(upload.content)) as archive:
        assert archive.namelist() == ["config.ini", "src/alpha.py", "strategy_description.json"]
    assert upload.name == "remote_alpha"


@pytest.mark.parametrize("missing", ["config.ini", "strategy.py", "strategy_description.json"])
def test_missing_package_file_fails_locally(strategy_directory, missing):
    (strategy_directory / missing).unlink()
    with pytest.raises(package.PackageError):
        package.build_strategy_upload(strategy_directory)


def test_stale_description_fails_locally(strategy_directory):
    (strategy_directory / "strategy.py").write_bytes(SAFE_STRATEGY + b"\nCHANGED = True\n")
    with pytest.raises(package.PackageError, match="源码不一致"):
        package.build_strategy_upload(strategy_directory)


def test_source_extension_is_portable_to_a_linux_server(strategy_directory):
    (strategy_directory / "strategy.py").rename(strategy_directory / "strategy.PY")
    (strategy_directory / "config.ini").write_text("[strategy]\nmodule = strategy.PY\n", encoding="utf-8")
    with pytest.raises(package.PackageError, match="Python 文件"):
        package.build_strategy_upload(strategy_directory)


def test_unsafe_source_uses_the_server_installation_policy(strategy_directory):
    source = b"import os\n" + SAFE_STRATEGY
    (strategy_directory / "strategy.py").write_bytes(source)
    (strategy_directory / "strategy_description.json").write_text(
        json.dumps(_description_manifest(source)), encoding="utf-8"
    )
    with pytest.raises(package.PackageError, match="源码校验失败"):
        package.build_strategy_upload(strategy_directory)


@pytest.mark.parametrize(
    "module", ["../escape.py", "src/../strategy.py", "C:/strategy.py", "/strategy.py", "src\\strategy.py"]
)
def test_nonportable_or_escaping_source_path_is_rejected(strategy_directory, module):
    (strategy_directory / "config.ini").write_text(f"[strategy]\nmodule = {module}\n", encoding="utf-8")
    with pytest.raises(package.PackageError, match="可移植"):
        package.build_strategy_upload(strategy_directory)


def test_symlink_input_is_rejected_without_requiring_windows_symlink_privileges(strategy_directory, monkeypatch):
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: self.name == "strategy.py" or original(self))
    with pytest.raises(package.PackageError, match="符号链接"):
        package.build_strategy_upload(strategy_directory)


def test_runtime_source_limit_is_checked_before_upload(strategy_directory, monkeypatch):
    monkeypatch.setattr(package, "MAX_SOURCE_BYTES", len(SAFE_STRATEGY) - 1)
    with pytest.raises(package.PackageError, match="超过"):
        package.build_strategy_upload(strategy_directory)


@pytest.mark.parametrize("name", ["", "../escape", "a/b", "a b", "x" * 81, "中文目录"])
def test_server_name_is_validated_before_upload(strategy_directory, name):
    with pytest.raises(package.PackageError, match="--name"):
        package.build_strategy_upload(strategy_directory, name=name)
