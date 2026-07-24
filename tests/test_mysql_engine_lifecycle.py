from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import sys
from threading import Barrier, Lock
from types import ModuleType, SimpleNamespace

import pytest

from data import mysql_support


pytestmark = pytest.mark.unit


class _FakeSQLAlchemyError(Exception):
    def __init__(self, message: str, *, orig: str | None = None) -> None:
        super().__init__(message)
        self.orig = orig if orig is not None else message


class _FakeMysqlCfg:
    def __init__(
        self,
        prefix: str = "mysql://primary",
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
    mysql_support.clear_mysql_engine_cache(dispose=True)


def teardown_function() -> None:
    mysql_support.clear_mysql_engine_cache(dispose=True)


def _install_fake_sqlalchemy(monkeypatch: pytest.MonkeyPatch, create_engine) -> None:
    sqlalchemy_module = ModuleType("sqlalchemy")
    exc_module = ModuleType("sqlalchemy.exc")
    sqlalchemy_module.create_engine = create_engine
    sqlalchemy_module.text = lambda sql: sql
    exc_module.SQLAlchemyError = _FakeSQLAlchemyError
    monkeypatch.setitem(sys.modules, "sqlalchemy", sqlalchemy_module)
    monkeypatch.setitem(sys.modules, "sqlalchemy.exc", exc_module)


def test_shutdown_mysql_engine_cache_disposes_each_process_owned_engine_once() -> None:
    disposed: list[str] = []

    class _Engine:
        def dispose(self) -> None:
            disposed.append("called")

    engine = _Engine()
    mysql_support._MYSQL_ENGINE_CACHE.update(
        {
            "mysql://primary/stock_data": engine,
            "mysql://alias/stock_data": engine,
        }
    )

    removed = mysql_support.shutdown_mysql_engine_cache()

    assert removed == 2
    assert disposed == ["called"]
    assert mysql_support._MYSQL_ENGINE_CACHE == {}


def test_get_mysql_engine_serializes_concurrent_cache_misses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker_count = 8
    start = Barrier(worker_count)
    create_calls: list[str] = []
    call_lock = Lock()

    class _FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query) -> None:
            pass

    class _FakeEngine:
        def connect(self) -> _FakeConnection:
            return _FakeConnection()

    def fake_create_engine(url: str, **kwargs):
        with call_lock:
            create_calls.append(url)
        return _FakeEngine()

    _install_fake_sqlalchemy(monkeypatch, fake_create_engine)
    cfg = SimpleNamespace(mysql=_FakeMysqlCfg())

    def get_engine() -> object:
        start.wait()
        return mysql_support._get_mysql_engine("stock_data", cfg=cfg)

    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        engines = list(pool.map(lambda _: get_engine(), range(worker_count)))

    assert all(engine is engines[0] for engine in engines)
    assert create_calls == ["mysql://primary/stock_data"]


def test_get_mysql_engine_disposes_failed_probe_engine_exactly_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dispose_calls: list[str] = []

    class _FakeConnection:
        def __enter__(self):
            raise _FakeSQLAlchemyError("connect failed", orig="unknown database")

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

    class _FakeEngine:
        def connect(self) -> _FakeConnection:
            return _FakeConnection()

        def dispose(self) -> None:
            dispose_calls.append("called")

    _install_fake_sqlalchemy(monkeypatch, lambda url, **kwargs: _FakeEngine())
    cfg = SimpleNamespace(mysql=_FakeMysqlCfg())

    with pytest.raises(mysql_support.DataSourceError, match="unknown database"):
        mysql_support._get_mysql_engine("stock_data", cfg=cfg)

    assert dispose_calls == ["called"]
    assert mysql_support._MYSQL_ENGINE_CACHE == {}


def test_get_mysql_engine_reuses_pre_cached_fallback_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_calls: list[str] = []
    dispose_calls: list[str] = []

    class _PrimaryConnection:
        def __enter__(self):
            raise _FakeSQLAlchemyError("connect failed", orig="Access denied for user")

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

    class _PrimaryEngine:
        def connect(self) -> _PrimaryConnection:
            return _PrimaryConnection()

        def dispose(self) -> None:
            dispose_calls.append("primary")

    def fake_create_engine(url: str, **kwargs):
        create_calls.append(url)
        return _PrimaryEngine()

    _install_fake_sqlalchemy(monkeypatch, fake_create_engine)
    fallback_cfg = _FakeMysqlCfg("mysql://fallback", user="fallback", password="fallback")
    cached_fallback = object()
    mysql_support._MYSQL_ENGINE_CACHE["mysql://fallback/stock_data"] = cached_fallback
    monkeypatch.setattr(mysql_support, "_load_mysql_cfg_from_files", lambda: fallback_cfg)
    primary_cfg = _FakeMysqlCfg(
        "mysql://primary",
        user="primary",
        password="primary",
        allow_local_auth_fallback=True,
    )

    engine = mysql_support._get_mysql_engine("stock_data", cfg=SimpleNamespace(mysql=primary_cfg))

    assert engine is cached_fallback
    assert create_calls == ["mysql://primary/stock_data"]
    assert dispose_calls == ["primary"]
    assert mysql_support._MYSQL_ENGINE_CACHE["mysql://primary/stock_data"] is cached_fallback


def test_different_primary_urls_share_one_fallback_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_calls: list[str] = []

    class _Connection:
        def __init__(self, url: str) -> None:
            self.url = url

        def __enter__(self):
            if "primary" in self.url:
                raise _FakeSQLAlchemyError("connect failed", orig="Access denied for user")
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

        def execute(self, query) -> None:
            pass

    class _Engine:
        def __init__(self, url: str) -> None:
            self.url = url

        def connect(self) -> _Connection:
            return _Connection(self.url)

        def dispose(self) -> None:
            pass

    def fake_create_engine(url: str, **kwargs):
        create_calls.append(url)
        return _Engine(url)

    _install_fake_sqlalchemy(monkeypatch, fake_create_engine)
    fallback_cfg = _FakeMysqlCfg("mysql://fallback", user="fallback", password="fallback")
    monkeypatch.setattr(mysql_support, "_load_mysql_cfg_from_files", lambda: fallback_cfg)

    engines = []
    for prefix in ("mysql://primary-a", "mysql://primary-b"):
        primary_cfg = _FakeMysqlCfg(
            prefix,
            user=prefix,
            password="bad",
            allow_local_auth_fallback=True,
        )
        engines.append(
            mysql_support._get_mysql_engine(
                "stock_data",
                cfg=SimpleNamespace(mysql=primary_cfg),
            )
        )

    assert engines[0] is engines[1]
    assert create_calls == [
        "mysql://primary-a/stock_data",
        "mysql://fallback/stock_data",
        "mysql://primary-b/stock_data",
    ]
