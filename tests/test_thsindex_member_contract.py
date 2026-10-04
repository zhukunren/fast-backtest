from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.market_data import _thsindex_member_table_name, read_thsindex_member_from_mysql
from data.mysql_support import TableNotFoundError

pytestmark = pytest.mark.unit


def _install_fake_sqlalchemy(monkeypatch: pytest.MonkeyPatch) -> None:
    sqlalchemy_module = ModuleType("sqlalchemy")
    sqlalchemy_module.text = lambda sql: sql
    monkeypatch.setitem(sys.modules, "sqlalchemy", sqlalchemy_module)


def test_thsindex_member_table_name_normalizes_case_and_separator() -> None:
    assert _thsindex_member_table_name("880001.TI") == "880001_ti"
    assert _thsindex_member_table_name("  880001.ti  ") == "880001_ti"


def test_read_thsindex_member_from_mysql_uses_mapped_table_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_sqlalchemy(monkeypatch)
    seen_exists: list[tuple[str, dict[str, str]]] = []
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_member_db="ths_index_member"))

    class _FakeResult:
        def fetchone(self):
            return (1,)

    class _FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query, params):
            seen_exists.append((str(query), dict(params)))
            return _FakeResult()

    class _FakeEngine:
        def connect(self):
            return _FakeConnection()

    member_df = pd.DataFrame({"ts_code": ["AAA.SZ"]})
    fake_engine = _FakeEngine()

    with (
        patch("data.market_data._get_mysql_engine", return_value=fake_engine),
        patch("data.market_data.pd.read_sql", return_value=member_df) as read_sql_mock,
    ):
        df = read_thsindex_member_from_mysql("880001.TI", cfg=cfg)

    assert seen_exists == [
        (
            "\n                SELECT 1\n                FROM information_schema.tables\n                WHERE table_schema = :db\n                  AND table_name = :tbl\n            ",
            {"db": "ths_index_member", "tbl": "880001_ti"},
        )
    ]
    read_sql_mock.assert_called_once_with("SELECT * FROM `880001_ti`", con=fake_engine)
    assert df.equals(member_df)


def test_read_thsindex_member_from_mysql_raises_table_not_found_with_mapped_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_fake_sqlalchemy(monkeypatch)
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_member_db="ths_index_member"))

    class _FakeResult:
        def fetchone(self):
            return None

    class _FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query, params):
            return _FakeResult()

    class _FakeEngine:
        def connect(self):
            return _FakeConnection()

    with patch("data.market_data._get_mysql_engine", return_value=_FakeEngine()):
        with pytest.raises(TableNotFoundError, match="ths_index_member.880001_ti") as exc_info:
            read_thsindex_member_from_mysql("880001.TI", cfg=cfg)

    assert "由 880001.TI 映射" in str(exc_info.value)


def test_read_thsindex_member_from_mysql_skips_data_query_when_table_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_sqlalchemy(monkeypatch)
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_member_db="ths_index_member"))

    class _FakeResult:
        def fetchone(self):
            return None

    class _FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query, params):
            return _FakeResult()

    class _FakeEngine:
        def connect(self):
            return _FakeConnection()

    with (
        patch("data.market_data._get_mysql_engine", return_value=_FakeEngine()),
        patch("data.market_data.pd.read_sql") as read_sql_mock,
    ):
        with pytest.raises(TableNotFoundError):
            read_thsindex_member_from_mysql("880001.TI", cfg=cfg)

    read_sql_mock.assert_not_called()
