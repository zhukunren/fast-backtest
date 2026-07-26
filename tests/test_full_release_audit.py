from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _load_tool(name: str):
    path = ROOT / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


audit_full_release = _load_tool("audit_full_release")


def test_full_release_audit_text_detects_private_values() -> None:
    text = "\n".join(
        [
            "db = 'mysql://user:password@example.test/db'",
            "path = 'C:\\Users\\alice\\secret'",
            "api_key = 'abc123abc123abc123'",
        ]
    )

    failures = audit_full_release.check_text(text, "sample.txt")

    assert any("database url with credentials" in failure for failure in failures)
    assert any("windows user path" in failure for failure in failures)
    assert any("generic secret assignment" in failure for failure in failures)


def test_full_release_audit_detects_unquoted_ini_credentials() -> None:
    text = "\n".join(
        [
            "[mysql]",
            "password = correct-horse-battery-staple",
            "[tushare]",
            "token = 0123456789abcdef0123456789abcdef",
        ]
    )

    failures = audit_full_release.check_text(text, "config.ini")

    assert failures == [
        "config.ini:2: possible generic secret assignment",
        "config.ini:4: possible generic secret assignment",
    ]


def test_full_release_audit_allows_ini_secret_placeholders() -> None:
    text = "\n".join(
        [
            "token = <secret>",
            "password = ${MYSQL_PASSWORD}",
            "api_key = %TUSHARE_TOKEN%",
            "secret = changeme-before-use",
            "access_token = example-token-value",
            "passwd = your_password_here",
            "pwd = missing-credential",
        ]
    )

    assert audit_full_release.check_text(text, "config.example.ini") == []


def test_full_release_audit_excludes_runtime_artifacts() -> None:
    assert audit_full_release._is_excluded(Path(".coverage"))
    assert audit_full_release._is_excluded(Path(".coverage.worker-1"))
    assert audit_full_release._is_excluded(Path("output/run.json"))
    assert audit_full_release._is_excluded(Path("docs/archive/old.md"))
    assert audit_full_release._is_excluded(Path("web/strategy_library/demo/run_meta/meta.json"))
    assert not audit_full_release._is_excluded(Path("docs/full/README.md"))


def test_full_release_audit_rejects_tracked_generated_build_artifacts(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    artifact = tmp_path / "dist" / "package.whl"
    artifact.parent.mkdir()
    artifact.write_bytes(b"wheel")

    class _Completed:
        stdout = b"dist/package.whl\0src/jshs/__init__.py\0"

    monkeypatch.setattr(audit_full_release.subprocess, "run", lambda *args, **kwargs: _Completed())

    assert audit_full_release.check_tracked_build_artifacts(tmp_path) == [
        "tracked generated build artifact: dist/package.whl"
    ]


def test_full_release_audit_passes_current_candidate() -> None:
    payload = audit_full_release.audit_full_release(ROOT)

    assert payload["ok"], payload["failures"]
    assert payload["files_checked"] > 0
