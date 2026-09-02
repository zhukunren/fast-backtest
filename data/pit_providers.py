"""Historical providers backed by validated point-in-time frames."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import pandas as pd

from core.invariants import capture_price_frame_invariants

from .pit_primitives import (
    PITDatasetSpec,
    PITContractError,
    assert_panel_preserved,
    frame_identity,
    json_safe,
    parse_pit_dates,
    validate_pit_frame,
)


_FALSE_VALUES = frozenset({"0", "false", "no", "off", "n", "inactive", "delisted", "d"})
_STOCK_CODE_KEYS = frozenset({"stock_code", "ts_code", "symbol", "ticker"})


class PITDataProvider:
    """Resolve validated records by key and historical trade date."""

    def __init__(
        self,
        frame: pd.DataFrame,
        *,
        spec: PITDatasetSpec | Mapping[str, Any],
        source: str = "pit",
        snapshot_identity: Mapping[str, Any] | None = None,
    ) -> None:
        self.spec = PITDatasetSpec.from_value(spec)
        self.source = str(source or self.spec.name)
        self.frame = validate_pit_frame(frame, self.spec, source=self.source)
        self.dataset_identity = frame_identity(self.frame, self.spec)
        self.snapshot_identity = MappingProxyType(dict(snapshot_identity or {}))

    def _date(self, value: Any) -> pd.Timestamp:
        parsed = parse_pit_dates(
            pd.Series([value]),
            source=self.source,
            column="trade_date",
            allow_missing=False,
        ).iloc[0]
        return pd.Timestamp(parsed)

    def _key_tuple(self, values: Any) -> tuple[str, ...]:
        raw_values = values if isinstance(values, (tuple, list)) else (values,)
        if len(raw_values) != len(self.spec.key_columns):
            raise PITContractError(
                f"{self.source} expected {len(self.spec.key_columns)} PIT key values, got {len(raw_values)}"
            )
        result: list[str] = []
        for column, value in zip(self.spec.key_columns, raw_values, strict=True):
            text = str(value or "").strip()
            if column.casefold() in _STOCK_CODE_KEYS:
                text = text.upper()
            if not text:
                raise PITContractError(f"{self.source} received an empty PIT key")
            result.append(text)
        return tuple(result)

    def records_as_of(self, trade_date: Any, *, key: Any | None = None) -> pd.DataFrame:
        date = self._date(trade_date)
        work = self.frame
        mask = (
            work[self.spec.effective_from_column].le(date)
            & work[self.spec.available_at_column].le(date)
        )
        end = work[self.spec.effective_to_column]
        mask &= end.isna() | end.ge(date)
        if key is not None:
            for column, expected in zip(self.spec.key_columns, self._key_tuple(key), strict=True):
                mask &= work[column].astype(str).eq(expected)
        candidates = work.loc[mask].copy()
        if candidates.empty:
            return candidates
        order = [*self.spec.key_columns, self.spec.effective_from_column, self.spec.available_at_column]
        return candidates.sort_values(order, kind="mergesort").drop_duplicates(
            subset=list(self.spec.key_columns),
            keep="last",
        )

    def record_as_of(self, trade_date: Any, *, key: Any) -> dict[str, Any] | None:
        records = self.records_as_of(trade_date, key=key)
        return None if records.empty else records.iloc[-1].to_dict()

    def join_panel(self, panel: pd.DataFrame, *, available_at_output_col: str = "") -> pd.DataFrame:
        if not isinstance(panel, pd.DataFrame):
            raise PITContractError("PIT join panel must be a pandas.DataFrame")
        required = {"trade_date", *self.spec.key_columns}
        missing = sorted(required - set(panel.columns), key=str.casefold)
        if missing:
            raise PITContractError(f"PIT join panel is missing columns: {missing}")
        outputs = [*self.spec.value_columns]
        if available_at_output_col:
            outputs.append(available_at_output_col)
        overlap = sorted(set(outputs) & set(panel.columns), key=str.casefold)
        if overlap:
            raise PITContractError(f"PIT join output columns already exist: {overlap}")
        expected = capture_price_frame_invariants(panel, error_cls=PITContractError)
        values: dict[str, list[Any]] = {column: [] for column in self.spec.value_columns}
        available: list[Any] = []
        missing_rows = 0
        for row in panel.to_dict(orient="records"):
            match = self.record_as_of(
                row["trade_date"],
                key=tuple(row[column] for column in self.spec.key_columns),
            )
            if match is None:
                missing_rows += 1
                for column in self.spec.value_columns:
                    values[column].append(pd.NA)
                available.append(pd.NaT)
                continue
            for column in self.spec.value_columns:
                values[column].append(match.get(column))
            available.append(match[self.spec.available_at_column])
        if missing_rows and self.spec.required:
            raise PITContractError(
                f"required PIT dataset {self.spec.name!r} has no record for {missing_rows} panel rows"
            )
        out = panel.copy()
        for column, column_values in values.items():
            out[column] = column_values
        if available_at_output_col:
            out[available_at_output_col] = pd.to_datetime(available)
        assert_panel_preserved(expected, out, source=f"PIT join {self.spec.name}")
        return out


@dataclass(frozen=True, slots=True)
class PITUniverseResolution:
    trade_date: str
    stock_codes: tuple[str, ...]
    snapshot_identity: Mapping[str, Any]

    @property
    def stock_code_list(self) -> tuple[str, ...]:
        return self.stock_codes

    def to_dict(self) -> dict[str, Any]:
        return {
            "trade_date": self.trade_date,
            "stock_codes": list(self.stock_codes),
            "stock_count": len(self.stock_codes),
            "snapshot_identity": json_safe(self.snapshot_identity),
        }


class UniverseProvider(PITDataProvider):
    """Resolve historical membership, listing and delisting state."""

    def candidate_codes(
        self,
        *,
        stock_codes: Iterable[object] | None = None,
        prefixes: Iterable[object] = (),
        exclude_bj: bool = False,
        exclude_st: bool = False,
    ) -> tuple[str, ...]:
        allowed = None if stock_codes is None else {self._key_tuple(code)[0] for code in stock_codes}
        prefix_values = tuple(sorted({str(value).strip().upper() for value in prefixes if str(value).strip()}, key=str.casefold))
        name_column = next((column for column in ("stock_name", "name") if column in self.frame.columns), None)
        selected: list[str] = []
        for record in self.frame.to_dict(orient="records"):
            code = str(record[self.spec.key_columns[0]]).strip().upper()
            if allowed is not None and code not in allowed:
                continue
            if prefix_values and not code.startswith(prefix_values):
                continue
            if exclude_bj and "BJ" in code:
                continue
            if exclude_st and name_column is not None:
                name = str(record.get(name_column) or "").strip().upper()
                if name.startswith(("ST", "*ST", "＊ST")):
                    continue
            selected.append(code)
        return tuple(sorted(set(selected), key=str.casefold))

    def _active_codes_as_of(self, trade_date: Any, allowed: set[str]) -> set[str]:
        records = self.records_as_of(trade_date)
        member_column = next(
            (column for column in ("is_member", "active", "listed") if column in records.columns),
            None,
        )
        active: set[str] = set()
        for record in records.to_dict(orient="records"):
            code = str(record[self.spec.key_columns[0]]).strip().upper()
            if code not in allowed:
                continue
            if member_column is None:
                included = True
            else:
                value = record.get(member_column)
                included = value if isinstance(value, bool) else str(value or "").strip().casefold() not in _FALSE_VALUES
            if included:
                active.add(code)
        return active

    def filter_panel(self, panel: pd.DataFrame, *, stock_codes: Iterable[object] | None = None) -> pd.DataFrame:
        if not isinstance(panel, pd.DataFrame):
            raise PITContractError("PIT universe panel must be a pandas.DataFrame")
        required = {"trade_date", self.spec.key_columns[0]}
        missing = sorted(required - set(panel.columns), key=str.casefold)
        if missing:
            raise PITContractError(f"PIT universe panel is missing columns: {missing}")
        allowed = set(self.candidate_codes(stock_codes=stock_codes))
        active_by_date = {
            self._date(raw_date): self._active_codes_as_of(raw_date, allowed)
            for raw_date in panel["trade_date"].drop_duplicates().tolist()
        }
        dates = pd.to_datetime(panel["trade_date"], errors="raise").dt.normalize()
        mask = [
            str(code).strip().upper() in active_by_date.get(date, set())
            for code, date in zip(panel[self.spec.key_columns[0]], dates, strict=True)
        ]
        return panel.loc[mask].copy()

    def resolve(self, trade_date: Any, *, stock_codes: Iterable[object] | None = None) -> PITUniverseResolution:
        records = self.records_as_of(trade_date)
        allowed = None if stock_codes is None else {self._key_tuple(code)[0] for code in stock_codes}
        member_column = next((column for column in ("is_member", "active", "listed") if column in records.columns), None)
        selected: list[str] = []
        for record in records.to_dict(orient="records"):
            code = str(record[self.spec.key_columns[0]]).strip().upper()
            if allowed is not None and code not in allowed:
                continue
            if member_column is None:
                active = True
            else:
                value = record.get(member_column)
                active = value if isinstance(value, bool) else str(value or "").strip().casefold() not in _FALSE_VALUES
            if active:
                selected.append(code)
        return PITUniverseResolution(
            trade_date=self._date(trade_date).strftime("%Y%m%d"),
            stock_codes=tuple(sorted(set(selected), key=str.casefold)),
            snapshot_identity=self.snapshot_identity,
        )

    def frame_as_of(self, trade_date: Any) -> pd.DataFrame:
        records = self.records_as_of(trade_date)
        if records.empty:
            return records
        member_column = next((column for column in ("is_member", "active", "listed") if column in records.columns), None)
        if member_column is not None:
            records = records.loc[
                records[member_column].map(
                    lambda value: value if isinstance(value, bool) else str(value or "").strip().casefold() not in _FALSE_VALUES
                )
            ]
        return records.sort_values(list(self.spec.key_columns), kind="mergesort").reset_index(drop=True)


class IndustryProvider(PITDataProvider):
    """Resolve an industry or theme mapping by historical effective date."""

    def resolve(
        self,
        trade_date: Any,
        *,
        stock_codes: Iterable[object] | None = None,
        industry_column: str = "industry",
    ) -> dict[str, Any]:
        if industry_column not in self.frame.columns:
            raise PITContractError(f"industry dataset is missing {industry_column!r}")
        allowed = None if stock_codes is None else {self._key_tuple(code)[0] for code in stock_codes}
        result = {
            str(record[self.spec.key_columns[0]]).strip().upper(): record.get(industry_column)
            for record in self.records_as_of(trade_date).to_dict(orient="records")
            if allowed is None or str(record[self.spec.key_columns[0]]).strip().upper() in allowed
        }
        if self.spec.required and allowed is not None:
            missing = sorted(allowed - set(result), key=str.casefold)
            if missing:
                raise PITContractError(f"industry mapping is missing stocks at {trade_date!r}: {missing[:5]}")
        return result


class CorporateActionProvider(PITDataProvider):
    """Expose corporate-action events after their visibility date."""

    def events_as_of(self, trade_date: Any, *, stock_code: object | None = None) -> pd.DataFrame:
        date = self._date(trade_date)
        work = self.frame
        mask = work[self.spec.effective_from_column].le(date) & work[self.spec.available_at_column].le(date)
        if stock_code is not None:
            for column, expected in zip(self.spec.key_columns, self._key_tuple(stock_code), strict=True):
                mask &= work[column].astype(str).eq(expected)
        return work.loc[mask].sort_values(
            [*self.spec.key_columns, self.spec.effective_from_column, self.spec.available_at_column],
            kind="mergesort",
        ).reset_index(drop=True)


__all__ = [
    "CorporateActionProvider",
    "IndustryProvider",
    "PITDataProvider",
    "PITUniverseResolution",
    "UniverseProvider",
]
