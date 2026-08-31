from __future__ import annotations

import pandas as pd
import pytest

import tools.updata_data as data_entry
from tools import update_data_storage as storage


pytestmark = pytest.mark.unit


class _Cursor:
    def __init__(self, schema_rows: list[tuple[str, str]], *, fail_on_batch: bool = False) -> None:
        self.schema_rows = schema_rows
        self.fail_on_batch = fail_on_batch
        self.commands: list[tuple[str, object | None]] = []
        self.batches: list[tuple[str, list[list[object]]]] = []
        self.closed = False

    def execute(self, sql: str, params: object | None = None) -> None:
        self.commands.append((sql, params))

    def fetchall(self) -> list[tuple[str, str]]:
        return self.schema_rows

    def executemany(self, sql: str, batch: list[list[object]]) -> None:
        if self.fail_on_batch:
            raise RuntimeError("simulated write failure")
        self.batches.append((sql, batch))

    def close(self) -> None:
        self.closed = True


class _Connection:
    def __init__(self, cursor: _Cursor) -> None:
        self.cursor_instance = cursor
        self.commit_count = 0
        self.rollback_count = 0
        self.close_count = 0
        self.ping_count = 0

    def cursor(self) -> _Cursor:
        return self.cursor_instance

    def commit(self) -> None:
        self.commit_count += 1

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.close_count += 1

    def ping(self, *, reconnect: bool) -> None:
        self.ping_count += 1


def _settings(*, dry_run: bool = False, batch_size: int = 2) -> storage.StorageSettings:
    return storage.StorageSettings(
        mysql_host="localhost",
        mysql_port=3306,
        mysql_user="tester",
        mysql_password="",
        mysql_charset="utf8mb4",
        db_pool_get_timeout=1.0,
        db_connect_timeout=1.0,
        batch_size=batch_size,
        dry_run=dry_run,
    )


def _pool(connection: _Connection) -> storage.ConnectionPools:
    return storage.ConnectionPools(
        1,
        settings_provider=lambda: _settings(),
        connect_fn=lambda **_kwargs: connection,
    )


def test_storage_policy_helpers_are_deterministic() -> None:
    assert storage.safe_table_name("000001.SZ") == "000001_sz"
    with pytest.raises(ValueError):
        storage.safe_table_name("bad-name!")
    assert storage.dtype_for("adj_factor") == "DECIMAL(20,6)"
    assert storage.dtype_for("close") == "DECIMAL(20,4)"
    assert storage.need_type_upgrade("decimal(10,2)", "DECIMAL(20,4)") is True
    assert storage.need_type_upgrade("decimal(20,4)", "DECIMAL(20,2)") is False
    sql = storage.compose_upsert_sql("prices", ["ts_code", "trade_date", "close"], False)
    assert "IFNULL(VALUES(`close`), `close`)" in sql


def test_write_df_to_mysql_normalizes_rows_and_uses_injected_pool() -> None:
    schema_rows = [
        ("ts_code", "varchar(20)"),
        ("name", "varchar(100)"),
        ("industry", "varchar(100)"),
        ("trade_date", "date"),
        ("close", "decimal(20,4)"),
    ]
    cursor = _Cursor(schema_rows)
    connection = _Connection(cursor)
    pool = _pool(connection)
    cache: dict[str, dict[str, str]] = {}
    logs: list[object] = []
    frame = pd.DataFrame({
        "ts_code": ["000001.SZ", "000001.SZ", "000001.SZ"],
        "trade_date": ["2024-01-02", "bad-date", "2024-01-03"],
        "close": [10.0, 11.0, 12.0],
        "empty_column": [None, None, None],
    })

    written = storage.write_df_to_mysql(
        "000001.SZ",
        "stock_data",
        "000001_sz",
        frame,
        ["ts_code", "trade_date", "close", "empty_column"],
        settings=_settings(batch_size=1),
        db_pools=pool,
        schema_cache=cache,
        logger=logs.append,
    )

    assert written == 2
    assert connection.commit_count == 1
    assert connection.rollback_count == 0
    assert connection.ping_count == 1
    assert len(cursor.batches) == 2
    assert [len(batch) for _, batch in cursor.batches] == [1, 1]
    assert "empty_column" not in cursor.batches[0][0]
    assert cache["stock_data.000001_sz"]["close"] == "decimal(20,4)"


def test_write_df_to_mysql_dry_run_skips_connection_and_reports_rows() -> None:
    cursor = _Cursor([])
    connection = _Connection(cursor)
    pool = _pool(connection)
    logs: list[object] = []
    frame = pd.DataFrame({
        "ts_code": ["000001.SZ"],
        "trade_date": ["2024-01-02"],
        "close": [10.0],
    })

    written = storage.write_df_to_mysql(
        "000001.SZ",
        "stock_data",
        "000001_sz",
        frame,
        ["ts_code", "trade_date", "close"],
        settings=_settings(dry_run=True),
        db_pools=pool,
        logger=logs.append,
    )

    assert written == 1
    assert connection.ping_count == 0
    assert any("DRY_RUN=1" in str(message) for message in logs)


def test_legacy_entrypoint_adapter_reads_current_storage_settings(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_write(*args, **kwargs):
        captured.update(kwargs)
        return 9

    monkeypatch.setattr(data_entry._storage, "write_df_to_mysql", fake_write)
    monkeypatch.setattr(data_entry, "MYSQL_HOST", "db.example")
    monkeypatch.setattr(data_entry, "MYSQL_PORT", 3307)
    monkeypatch.setattr(data_entry, "MYSQL_PWD", "runtime-secret")
    monkeypatch.setattr(data_entry, "DRY_RUN", True)

    result = data_entry.write_df_to_mysql(
        "000001.SZ",
        "stock_data",
        "000001_sz",
        pd.DataFrame(),
        ["ts_code"],
        only_update_missing=True,
    )

    settings = captured["settings"]
    assert result == 9
    assert settings.mysql_host == "db.example"
    assert settings.mysql_port == 3307
    assert settings.mysql_password == "runtime-secret"
    assert settings.dry_run is True
    assert settings.only_update_missing is True


def test_legacy_entrypoint_writer_reaches_storage_owner(monkeypatch) -> None:
    schema_rows = [
        ("ts_code", "varchar(20)"),
        ("name", "varchar(100)"),
        ("industry", "varchar(100)"),
        ("trade_date", "date"),
        ("close", "decimal(20,4)"),
    ]
    cursor = _Cursor(schema_rows)
    connection = _Connection(cursor)
    pool = _pool(connection)
    logs: list[object] = []
    frame = pd.DataFrame({
        "ts_code": ["000001.SZ"],
        "trade_date": ["2024-01-02"],
        "close": [10.0],
    })
    data_entry._TABLE_SCHEMA_CACHE.clear()
    monkeypatch.setattr(data_entry, "DB_POOLS", pool)
    monkeypatch.setattr(data_entry, "DRY_RUN", False)
    monkeypatch.setattr(data_entry, "_log", logs.append)

    written = data_entry.write_df_to_mysql(
        "000001.SZ",
        "stock_data",
        "000001_sz",
        frame,
        ["ts_code", "trade_date", "close"],
    )

    assert written == 1
    assert connection.commit_count == 1
    assert len(cursor.batches) == 1
    assert pool.pools["stock_data"].qsize() == 1
