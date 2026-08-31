"""Explicit dependency container for the data update runner."""
from __future__ import annotations

from collections.abc import Callable, MutableMapping
from dataclasses import dataclass, field
from typing import Any


OWNER_NAME_BY_FIELD: dict[str, str] = {
    "apply_symbol_meta": "_apply_symbol_meta",
    "effective_max_workers": "_effective_max_workers",
    "format_date_list": "_format_date_list",
    "industry_maps": "_INDUSTRY_MAPS",
    "joblib_parallel": "_joblib_parallel",
    "log": "_log",
    "name_maps": "_NAME_MAPS",
    "normalize_etf_basic_df": "_normalize_etf_basic_df",
    "parse_tokens": "_parse_tokens",
    "resolve_ts_tokens": "_resolve_ts_tokens",
    "warm_symbol_meta": "_warm_symbol_meta",
    "api_max_concurrency": "API_MAX_CONCURRENCY",
    "check_missing_gaps": "CHECK_MISSING_GAPS",
    "db_pools": "DB_POOLS",
    "etf_basic_fields": "ETF_BASIC_FIELDS",
    "get_db_name": "get_db_name",
    "get_effective_start_date": "get_effective_start_date",
    "get_open_trade_dates": "get_open_trade_dates",
    "missing_scan_max_days": "MISSING_SCAN_MAX_DAYS",
    "preflight_mysql_for_symbol_types": "preflight_mysql_for_symbol_types",
    "prepare_bar_df": "prepare_bar_df",
    "pro_bar_adj": "PRO_BAR_ADJ",
    "read_empty_daily_dates": "read_empty_daily_dates",
    "read_existing_trade_dates": "read_existing_trade_dates",
    "run_step": "run_step",
    "safe_table_name": "safe_table_name",
    "tqdm": "tqdm",
    "trade_cal_exchange": "TRADE_CAL_EXCHANGE",
    "ts_call": "ts_call",
    "ts_call_range": "ts_call_range",
    "ts_max_rows_ext": "TS_MAX_ROWS_EXT",
    "write_df_to_mysql": "write_df_to_mysql",
    "mysql_host": "MYSQL_HOST",
    "mysql_port": "MYSQL_PORT",
    "mysql_user": "MYSQL_USER",
    "mysql_password": "MYSQL_PWD",
    "mysql_charset": "MYSQL_CHARSET",
    "mysql_stock_db": "MYSQL_STOCK_DB",
    "mysql_index_db": "MYSQL_INDEX_DB",
    "mysql_etf_db": "MYSQL_ETF_DB",
    "cli_ts_tokens": "_CLI_TS_TOKENS",
    "ts_tokens": "TS_TOKENS",
    "ts_pool": "_TS_POOL",
    "dry_run": "DRY_RUN",
}
REQUIRED_OWNER_NAMES = tuple(sorted(OWNER_NAME_BY_FIELD.values(), key=str.casefold))


@dataclass(slots=True)
class UpdateRuntime:
    apply_symbol_meta: Callable[..., Any]
    effective_max_workers: Callable[..., int]
    format_date_list: Callable[..., str]
    industry_maps: dict[str, dict[str, str]]
    joblib_parallel: Callable[..., list[Any]]
    log: Callable[[Any], None]
    name_maps: dict[str, dict[str, str]]
    normalize_etf_basic_df: Callable[..., Any]
    parse_tokens: Callable[[str | None], list[str]]
    resolve_ts_tokens: Callable[[], list[str]]
    warm_symbol_meta: Callable[[str], None]
    api_max_concurrency: int
    check_missing_gaps: bool
    db_pools: Any
    etf_basic_fields: str
    get_db_name: Callable[[str], str]
    get_effective_start_date: Callable[..., tuple[str, Any]]
    get_open_trade_dates: Callable[..., list[Any]]
    missing_scan_max_days: int
    preflight_mysql_for_symbol_types: Callable[[list[str]], None]
    prepare_bar_df: Callable[..., Any]
    pro_bar_adj: str
    read_empty_daily_dates: Callable[..., list[Any]]
    read_existing_trade_dates: Callable[..., list[Any]]
    run_step: Callable[..., Any]
    safe_table_name: Callable[[str], str]
    tqdm: Callable[..., Any]
    trade_cal_exchange: str
    ts_call: Callable[..., Any]
    ts_call_range: Callable[..., Any]
    ts_max_rows_ext: int
    write_df_to_mysql: Callable[..., int]
    mysql_host: Any
    mysql_port: int
    mysql_user: Any
    mysql_password: Any
    mysql_charset: Any
    mysql_stock_db: Any
    mysql_index_db: Any
    mysql_etf_db: Any
    cli_ts_tokens: list[str]
    ts_tokens: list[str]
    ts_pool: Any
    dry_run: bool
    owner_namespace: MutableMapping[str, Any] = field(repr=False)

    @classmethod
    def from_namespace(cls, namespace: MutableMapping[str, Any]) -> "UpdateRuntime":
        missing = [name for name in REQUIRED_OWNER_NAMES if name not in namespace]
        if missing:
            raise RuntimeError(f"update runtime dependencies missing: {', '.join(missing)}")
        values = {
            field_name: namespace[owner_name]
            for field_name, owner_name in OWNER_NAME_BY_FIELD.items()
        }
        return cls(**values, owner_namespace=namespace)

    def publish(self, *field_names: str) -> None:
        for field_name in field_names:
            try:
                owner_name = OWNER_NAME_BY_FIELD[field_name]
            except KeyError as exc:
                raise ValueError(f"unsupported update runtime field: {field_name}") from exc
            self.owner_namespace[owner_name] = getattr(self, field_name)


__all__ = ["OWNER_NAME_BY_FIELD", "REQUIRED_OWNER_NAMES", "UpdateRuntime"]
