"""Stable contracts and aggregation state for Panel builds."""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

from data.incomplete_ohlcv import (
    DEFAULT_INCOMPLETE_OHLCV_POLICY,
    INCOMPLETE_OHLCV_DIAGNOSTIC_ATTR,
    IncompleteOhlcvAuditAccumulator,
)
from data.local_source import _coerce_trade_date_series

DEFAULT_OUTPUT = "data/panel_cache/stock_daily.parquet"
DEFAULT_COLUMNS = ("trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount")
REQUIRED_COLUMNS = ("trade_date", "stock_code")
TUSHARE_STOCK_BASIC_FIELDS = "ts_code,symbol,name,area,industry,list_date"
TUSHARE_TRADE_CAL_FIELDS = "exchange,cal_date,is_open,pretrade_date"
STOCK_BASIC_FILENAME = "stock_basic.csv"
TRADE_CALENDAR_FILENAME = "trade_calendar.csv"
TUSHARE_META_COLUMNS = {"symbol", "name", "area", "industry", "list_date"}
NUMERIC_COLUMNS = {"open", "high", "low", "close", "volume", "vol", "amount"}
STOCK_CODE_RE = re.compile(r"^(?P<code>\d{6})\.(?P<market>SZ|SH|BJ)$", re.IGNORECASE)
STOCK_TABLE_RE = re.compile(r"^(?P<code>\d{6})_(?P<market>sz|sh|bj)$", re.IGNORECASE)


@dataclass(frozen=True)
class VerifyStats:
    rows: int
    stocks: int
    min_trade_date: str | None
    max_trade_date: str | None
    duplicate_keys: int
    columns: list[str]
    symbol_coverage: list[dict[str, object]]
    incomplete_ohlcv: dict[str, object]


@dataclass(frozen=True)
class BuildStats:
    source_table: str
    output: str
    rows: int
    stocks: int
    min_trade_date: str | None
    max_trade_date: str | None
    duplicate_keys: int
    mode: str
    manifest: str | None
    elapsed_sec: float
    verify: VerifyStats | None = None
    incomplete_ohlcv: dict[str, object] | None = None
    sidecars: dict[str, dict[str, object]] | None = None


class StatsAccumulator:
    def __init__(
        self,
        columns: list[str],
        *,
        incomplete_ohlcv_policy: str = DEFAULT_INCOMPLETE_OHLCV_POLICY,
        audit_source: str = "tools.build_panel_parquet",
        track_duplicate_keys: bool = False,
    ) -> None:
        self.rows = 0
        self.stocks: set[str] = set()
        self.min_trade_date: pd.Timestamp | None = None
        self.max_trade_date: pd.Timestamp | None = None
        self.duplicate_keys = 0
        self.columns = list(columns)
        self.symbol_coverage: dict[str, dict[str, object]] = {}
        self.incomplete_ohlcv = IncompleteOhlcvAuditAccumulator(incomplete_ohlcv_policy, audit_source)
        self._seen_dates: dict[str, pd.DatetimeIndex] | None = {} if track_duplicate_keys else None

    def add_incomplete_ohlcv(self, frame: pd.DataFrame) -> None:
        diagnostic = frame.attrs.get(INCOMPLETE_OHLCV_DIAGNOSTIC_ATTR)
        if isinstance(diagnostic, dict):
            self.incomplete_ohlcv.add(diagnostic)

    def add(self, frame: pd.DataFrame) -> None:
        if frame.empty:
            return
        dates = _coerce_trade_date_series(frame["trade_date"])
        self.rows += int(len(frame))
        self.stocks.update(str(code) for code in frame["stock_code"].dropna().unique())
        self.duplicate_keys += int(frame.duplicated(["stock_code", "trade_date"]).sum())
        batch_min, batch_max = dates.min(), dates.max()
        self.min_trade_date = batch_min if self.min_trade_date is None else min(self.min_trade_date, batch_min)
        self.max_trade_date = batch_max if self.max_trade_date is None else max(self.max_trade_date, batch_max)
        self.columns = list(frame.columns)
        keys = pd.DataFrame({"stock_code": frame["stock_code"], "trade_date": dates})
        for code, group in keys.groupby("stock_code", sort=False):
            code_text = str(code).strip().upper()
            group_dates = pd.to_datetime(group["trade_date"], errors="coerce").dropna()
            if group_dates.empty:
                continue
            duplicate_count = int(group.duplicated(["stock_code", "trade_date"]).sum())
            if self._seen_dates is not None:
                unique_dates = pd.DatetimeIndex(group_dates.unique())
                prior_dates = self._seen_dates.get(code_text)
                if prior_dates is not None:
                    combined_dates = prior_dates.union(unique_dates)
                    cross_batch_duplicates = len(prior_dates) + len(unique_dates) - len(combined_dates)
                    self.duplicate_keys += cross_batch_duplicates
                    duplicate_count += cross_batch_duplicates
                    unique_dates = combined_dates
                self._seen_dates[code_text] = unique_dates
            if not code_text:
                continue
            rows = int(len(group))
            prior = self.symbol_coverage.get(code_text)
            if prior is None:
                self.symbol_coverage[code_text] = {
                    "stock_code": code_text,
                    "rows": rows,
                    "min_trade_date": group_dates.min(),
                    "max_trade_date": group_dates.max(),
                    "duplicate_keys": duplicate_count,
                }
            else:
                prior["rows"] = int(prior.get("rows") or 0) + rows
                prior["min_trade_date"] = min(prior["min_trade_date"], group_dates.min())
                prior["max_trade_date"] = max(prior["max_trade_date"], group_dates.max())
                prior["duplicate_keys"] = int(prior.get("duplicate_keys") or 0) + duplicate_count

    def snapshot(self) -> VerifyStats:
        coverage = []
        for code, row in sorted(self.symbol_coverage.items(), key=lambda item: str(item[0]).casefold()):
            coverage.append(
                {
                    "stock_code": code,
                    "rows": int(row.get("rows") or 0),
                    "min_trade_date": pd.Timestamp(row["min_trade_date"]).strftime("%Y-%m-%d"),
                    "max_trade_date": pd.Timestamp(row["max_trade_date"]).strftime("%Y-%m-%d"),
                    "duplicate_keys": int(row.get("duplicate_keys") or 0),
                }
            )
        return VerifyStats(
            rows=self.rows,
            stocks=len(self.stocks),
            min_trade_date=self.min_trade_date.strftime("%Y-%m-%d") if self.min_trade_date is not None else None,
            max_trade_date=self.max_trade_date.strftime("%Y-%m-%d") if self.max_trade_date is not None else None,
            duplicate_keys=self.duplicate_keys,
            columns=list(self.columns),
            symbol_coverage=coverage,
            incomplete_ohlcv=self.incomplete_ohlcv.snapshot().to_dict(),
        )


__all__ = [
    "BuildStats",
    "DEFAULT_COLUMNS",
    "DEFAULT_OUTPUT",
    "NUMERIC_COLUMNS",
    "REQUIRED_COLUMNS",
    "STOCK_BASIC_FILENAME",
    "STOCK_CODE_RE",
    "STOCK_TABLE_RE",
    "StatsAccumulator",
    "TRADE_CALENDAR_FILENAME",
    "TUSHARE_META_COLUMNS",
    "TUSHARE_STOCK_BASIC_FIELDS",
    "TUSHARE_TRADE_CAL_FIELDS",
    "VerifyStats",
]
