from __future__ import annotations

from types import SimpleNamespace

import pytest

from web import tushare_runtime


pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        ("https://t.xiaodefa.top/", "https://t.xiaodefa.top"),
        ("http://127.0.0.1:8080/dataapi///", "http://127.0.0.1:8080/dataapi"),
    ],
)
def test_normalize_tushare_http_url(raw_url: str, expected: str) -> None:
    assert tushare_runtime.normalize_tushare_http_url(raw_url) == expected


@pytest.mark.parametrize(
    "raw_url",
    [
        "",
        "t.xiaodefa.top",
        "ftp://t.xiaodefa.top",
        "https://user:secret@t.xiaodefa.top",
        "https://t.xiaodefa.top?route=dataapi",
        "https://t.xiaodefa.top#dataapi",
        "https://t.xiaodefa.top/bad path",
        "https://t.xiaodefa.top:99999",
    ],
)
def test_normalize_tushare_http_url_rejects_unsafe_values(raw_url: str) -> None:
    with pytest.raises(ValueError, match="TUSHARE_HTTP_URL"):
        tushare_runtime.normalize_tushare_http_url(raw_url)


def test_configure_tushare_http_url_changes_data_api_class(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tushare.pro.client import DataApi

    monkeypatch.setattr(DataApi, "_DataApi__http_url", "https://sdk.example/dataapi")

    configured = tushare_runtime.configure_tushare_http_url(
        {"TUSHARE_HTTP_URL": "https://t.xiaodefa.top/"}
    )

    assert configured == "https://t.xiaodefa.top"
    assert DataApi._DataApi__http_url == configured


def test_configure_tushare_http_url_without_setting_does_not_import_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imported = SimpleNamespace(value=False)
    original_import = __import__

    def guarded_import(name, *args, **kwargs):
        if name == "tushare.pro.client":
            imported.value = True
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", guarded_import)

    assert tushare_runtime.configure_tushare_http_url({}) is None
    assert imported.value is False
