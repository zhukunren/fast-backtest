"""Shared fixtures for MySQL daily alias contract tests."""
from __future__ import annotations

from types import SimpleNamespace

from data import market_data


def make_cfg():
    return SimpleNamespace(mysql=SimpleNamespace(stock_db="stock_data", index_db="index_data"))


def mysql_context(
    *,
    db_name: str = "stock_data",
    code_label: str = "symbol_code",
    code_value: str = "AAA.SZ",
    start_date: str | None = "20240101",
    end_date: str | None = "20240131",
):
    return market_data._MysqlReadContext(
        db_name=db_name,
        code_label=code_label,
        code_value=code_value,
        start_date=start_date,
        end_date=end_date,
    )


__all__ = ["make_cfg", "mysql_context"]
