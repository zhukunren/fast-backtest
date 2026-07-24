from __future__ import annotations

import sys
import json
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data import mysql_support


pytestmark = pytest.mark.unit


class _FakeSQLAlchemyError(Exception):
    def __init__(self, message: str, *, orig: str | None = None) -> None:
        super().__init__(message)
        self.orig = orig if orig is not None else message


class _FakeMysqlCfg:
    def __init__(
        self,
        prefix: str,
        *,
        user: str = "user",
        password: str = "password",
        allow_local_auth_fallback: bool = False,
    ) -> None:
        self.prefix = prefix
        self.user = user
        self.password = password
        self.allow_local_auth_fallback = allow_local_auth_fallback

    def sqlalchemy_url(self, db_name: str) -> str:
        return f"{self.prefix}/{db_name}"


def setup_function() -> None:
    mysql_support._MYSQL_ENGINE_CACHE.clear()


def _install_fake_sqlalchemy(monkeypatch: pytest.MonkeyPatch, create_engine) -> None:
    sqlalchemy_module = ModuleType("sqlalchemy")
    exc_module = ModuleType("sqlalchemy.exc")
    sqlalchemy_module.create_engine = create_engine
    sqlalchemy_module.text = lambda sql: sql
    exc_module.SQLAlchemyError = _FakeSQLAlchemyError
    monkeypatch.setitem(sys.modules, "sqlalchemy", sqlalchemy_module)
    monkeypatch.setitem(sys.modules, "sqlalchemy.exc", exc_module)


def test_get_mysql_engine_uses_conservative_single_connection_pool_and_url_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_calls: list[tuple[str, dict[str, object]]] = []
    seen_queries: list[str] = []

    class _FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query) -> None:
            seen_queries.append(str(query))

    class _FakeEngine:
        def __init__(self, url: str) -> None:
            self.url = url

        def connect(self) -> _FakeConnection:
            return _FakeConnection()

    def fake_create_engine(url: str, **kwargs):
        create_calls.append((url, dict(kwargs)))
        return _FakeEngine(url)

    _install_fake_sqlalchemy(monkeypatch, fake_create_engine)
    cfg = SimpleNamespace(mysql=_FakeMysqlCfg("mysql://primary", user="tester", password="secret"))

    first = mysql_support._get_mysql_engine("stock_data", cfg=cfg)
    second = mysql_support._get_mysql_engine("stock_data", cfg=cfg)

    assert first is second
    assert create_calls == [
        (
            "mysql://primary/stock_data",
            {
                "pool_pre_ping": True,
                "pool_size": 1,
                "max_overflow": 0,
            },
        )
    ]
    assert seen_queries == ["SELECT 1"]
    assert mysql_support._MYSQL_ENGINE_CACHE == {"mysql://primary/stock_data": first}


def test_get_mysql_engine_accepts_injected_config_loader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_calls: list[str] = []

    class _FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query) -> None:
            pass

    class _FakeEngine:
        def __init__(self, url: str) -> None:
            self.url = url

        def connect(self) -> _FakeConnection:
            return _FakeConnection()

    def fake_create_engine(url: str, **kwargs):
        create_calls.append(url)
        return _FakeEngine(url)

    _install_fake_sqlalchemy(monkeypatch, fake_create_engine)
    cfg = SimpleNamespace(mysql=_FakeMysqlCfg("mysql://loader", user="tester", password="secret"))

    engine = mysql_support._get_mysql_engine("stock_data", cfg=None, config_loader=lambda: cfg)

    assert engine.url == "mysql://loader/stock_data"
    assert create_calls == ["mysql://loader/stock_data"]


def test_clear_mysql_engine_cache_optionally_disposes_cached_engines() -> None:
    disposed: list[str] = []

    class _Engine:
        def dispose(self) -> None:
            disposed.append("called")

    mysql_support._MYSQL_ENGINE_CACHE["mysql://primary/stock_data"] = _Engine()

    removed = mysql_support.clear_mysql_engine_cache(dispose=True)

    assert removed == 1
    assert disposed == ["called"]
    assert mysql_support._MYSQL_ENGINE_CACHE == {}


def test_mysql_engine_cache_snapshot_reports_pool_policy_without_connecting() -> None:
    class _Engine:
        def dispose(self) -> None:
            pass

    mysql_support._MYSQL_ENGINE_CACHE["mysql://primary/index_data"] = object()
    mysql_support._MYSQL_ENGINE_CACHE["mysql://primary/stock_data"] = _Engine()

    snapshot = mysql_support.mysql_engine_cache_snapshot()

    assert snapshot["size"] == 2
    assert snapshot["urls"] == ["mysql://primary/index_data", "mysql://primary/stock_data"]
    assert snapshot["pool_policy"] == {"pool_size": 1, "max_overflow": 0, "pool_pre_ping": True}
    assert snapshot["dispose_supported_count"] == 1


def test_mysql_config_diagnostics_redacts_password_and_lists_databases() -> None:
    cfg = SimpleNamespace(
        mysql=SimpleNamespace(
            host="db.local",
            port=3306,
            user="tester",
            password="secret",
            driver="pymysql",
            allow_local_auth_fallback=False,
            stock_db="stock_data",
            index_db="index_data",
            ths_index_db="ths_index_daily",
            ths_index_member_db="ths_index_member",
        )
    )

    mysql_support._MYSQL_ENGINE_CACHE[
        "mysql+pymysql://tester:cache_secret@db.local:3306/stock_data"
    ] = object()

    diag = mysql_support.mysql_config_diagnostics(cfg=cfg)

    serialized = json.dumps(diag, ensure_ascii=False)
    assert "password" not in serialized
    assert "cache_secret" not in serialized
    assert "mysql+pymysql://tester:***@db.local:3306/stock_data" in serialized
    assert diag["host"] == "db.local"
    assert diag["allow_local_auth_fallback"] is False
    assert diag["databases"]["stock_db"] == "stock_data"


def test_mysql_config_diagnostics_accepts_injected_config_loader() -> None:
    cfg = SimpleNamespace(
        mysql=SimpleNamespace(
            host="loader.db",
            port=3307,
            user="loader",
            password="secret",
            driver="pymysql",
            stock_db="loader_stock",
            index_db="loader_index",
            ths_index_db="loader_ths",
            ths_index_member_db="loader_member",
        )
    )

    diag = mysql_support.mysql_config_diagnostics(cfg=None, config_loader=lambda: cfg)

    assert diag["host"] == "loader.db"
    assert diag["port"] == 3307
    assert diag["databases"]["stock_db"] == "loader_stock"


def test_get_mysql_engine_falls_back_to_file_cfg_after_access_denied(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    create_calls: list[str] = []
    seen_queries: list[tuple[str, str]] = []

    class _FakeConnection:
        def __init__(self, url: str) -> None:
            self.url = url

        def __enter__(self):
            if "primary" in self.url:
                raise _FakeSQLAlchemyError("connect failed", orig="Access denied for user")
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query) -> None:
            seen_queries.append((self.url, str(query)))

    class _FakeEngine:
        def __init__(self, url: str) -> None:
            self.url = url

        def connect(self) -> _FakeConnection:
            return _FakeConnection(self.url)

    def fake_create_engine(url: str, **kwargs):
        create_calls.append(url)
        return _FakeEngine(url)

    _install_fake_sqlalchemy(monkeypatch, fake_create_engine)

    primary_cfg = _FakeMysqlCfg(
        "mysql://primary",
        user="bad_user",
        password="bad_password",
        allow_local_auth_fallback=True,
    )
    fallback_cfg = _FakeMysqlCfg("mysql://fallback", user="good_user", password="good_password")
    monkeypatch.setattr(mysql_support, "_load_mysql_cfg_from_files", lambda: fallback_cfg)

    engine = mysql_support._get_mysql_engine("stock_data", cfg=SimpleNamespace(mysql=primary_cfg))
    cached = mysql_support._get_mysql_engine("stock_data", cfg=SimpleNamespace(mysql=primary_cfg))

    assert engine.url == "mysql://fallback/stock_data"
    assert cached is engine
    assert create_calls == ["mysql://primary/stock_data", "mysql://fallback/stock_data"]
    assert seen_queries == [("mysql://fallback/stock_data", "SELECT 1")]
    assert mysql_support._MYSQL_ENGINE_CACHE == {
        "mysql://primary/stock_data": engine,
        "mysql://fallback/stock_data": engine,
    }
    assert "mysql_login_failed_fallback_used db=stock_data" in caplog.text


def test_get_mysql_engine_does_not_read_file_fallback_unless_explicitly_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fallback_calls: list[str] = []

    class _FakeConnection:
        def __enter__(self):
            raise _FakeSQLAlchemyError("connect failed", orig="Access denied for user")

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

    class _FakeEngine:
        def connect(self) -> _FakeConnection:
            return _FakeConnection()

    _install_fake_sqlalchemy(monkeypatch, lambda url, **kwargs: _FakeEngine())
    monkeypatch.setattr(mysql_support, "_load_mysql_cfg_from_files", lambda: fallback_calls.append("called"))
    cfg = SimpleNamespace(mysql=_FakeMysqlCfg("mysql://primary", user="tester", password="secret"))

    with pytest.raises(mysql_support.DataSourceError, match="allow_local_auth_fallback 未启用"):
        mysql_support._get_mysql_engine("stock_data", cfg=cfg)

    assert fallback_calls == []


def test_get_mysql_engine_does_not_fallback_for_non_auth_sqlalchemy_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fallback_calls: list[str] = []

    class _FakeConnection:
        def __enter__(self):
            raise _FakeSQLAlchemyError("connect failed", orig="unknown database 'stock_data'")

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query) -> None:
            raise AssertionError("should not execute query after connect failure")

    class _FakeEngine:
        def connect(self) -> _FakeConnection:
            return _FakeConnection()

    def fake_create_engine(url: str, **kwargs):
        return _FakeEngine()

    _install_fake_sqlalchemy(monkeypatch, fake_create_engine)
    monkeypatch.setattr(mysql_support, "_load_mysql_cfg_from_files", lambda: fallback_calls.append("called"))
    cfg = SimpleNamespace(mysql=_FakeMysqlCfg("mysql://primary", user="tester", password="secret"))

    with pytest.raises(mysql_support.DataSourceError, match="db='stock_data'") as exc_info:
        mysql_support._get_mysql_engine("stock_data", cfg=cfg)

    text = str(exc_info.value)
    assert "mysql://primary/stock_data" in text
    assert "unknown database 'stock_data'" in text
    assert fallback_calls == []
    assert mysql_support._MYSQL_ENGINE_CACHE == {}


def test_get_mysql_engine_redacts_password_in_non_auth_connection_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeConnection:
        def __enter__(self):
            raise _FakeSQLAlchemyError(
                "connect failed",
                orig=(
                    "could not connect to "
                    "mysql+pymysql://tester:plain_secret@localhost:3306/stock_data?charset=utf8mb4"
                ),
            )

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query) -> None:
            raise AssertionError("should not execute query after connect failure")

    class _FakeEngine:
        def connect(self) -> _FakeConnection:
            return _FakeConnection()

    def fake_create_engine(url: str, **kwargs):
        return _FakeEngine()

    _install_fake_sqlalchemy(monkeypatch, fake_create_engine)
    cfg = SimpleNamespace(mysql=_FakeMysqlCfg("mysql+pymysql://tester:cfg_secret@localhost:3306", user="tester"))

    with pytest.raises(mysql_support.DataSourceError) as exc_info:
        mysql_support._get_mysql_engine("stock_data", cfg=cfg)

    text = str(exc_info.value)
    assert "plain_secret" not in text
    assert "cfg_secret" not in text
    assert "mysql+pymysql://tester:***@localhost:3306/stock_data" in text


def test_format_sa_error_prefers_orig_and_falls_back_when_orig_missing_or_blank() -> None:
    class _PlainError(Exception):
        pass

    assert (
        mysql_support._format_sa_error(
            _FakeSQLAlchemyError("wrapped message", orig="Access denied for user")
        )
        == "Access denied for user"
    )
    assert mysql_support._format_sa_error(_FakeSQLAlchemyError("wrapped message", orig="")) == "wrapped message"
    assert mysql_support._format_sa_error(_PlainError("plain message")) == "plain message"


def test_is_access_denied_matches_case_insensitively() -> None:
    assert mysql_support._is_access_denied("ACCESS DENIED for user 'root'") is True
    assert mysql_support._is_access_denied("unknown database 'stock_data'") is False


def test_mysql_credentials_match_requires_same_user_and_password() -> None:
    primary = _FakeMysqlCfg("mysql://primary", user="tester", password="secret")
    same = _FakeMysqlCfg("mysql://fallback", user="tester", password="secret")
    diff_user = _FakeMysqlCfg("mysql://fallback", user="other", password="secret")
    diff_password = _FakeMysqlCfg("mysql://fallback", user="tester", password="other")

    assert mysql_support._mysql_credentials_match(primary, same) is True
    assert mysql_support._mysql_credentials_match(primary, diff_user) is False
    assert mysql_support._mysql_credentials_match(primary, diff_password) is False


def test_get_mysql_engine_does_not_retry_fallback_when_file_cfg_credentials_match_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_calls: list[str] = []

    class _FakeConnection:
        def __enter__(self):
            raise _FakeSQLAlchemyError("connect failed", orig="ACCESS DENIED FOR USER")

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query) -> None:
            raise AssertionError("should not execute query after connect failure")

    class _FakeEngine:
        def connect(self) -> _FakeConnection:
            return _FakeConnection()

    def fake_create_engine(url: str, **kwargs):
        create_calls.append(url)
        return _FakeEngine()

    _install_fake_sqlalchemy(monkeypatch, fake_create_engine)
    primary_cfg = _FakeMysqlCfg(
        "mysql://primary",
        user="tester",
        password="secret",
        allow_local_auth_fallback=True,
    )
    fallback_cfg = _FakeMysqlCfg("mysql://fallback", user="tester", password="secret")
    monkeypatch.setattr(mysql_support, "_load_mysql_cfg_from_files", lambda: fallback_cfg)

    with pytest.raises(mysql_support.DataSourceError, match="SQL 登录被拒绝: db='stock_data' user='tester'"):
        mysql_support._get_mysql_engine("stock_data", cfg=SimpleNamespace(mysql=primary_cfg))

    assert create_calls == ["mysql://primary/stock_data"]
    assert mysql_support._MYSQL_ENGINE_CACHE == {}
