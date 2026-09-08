"""Historical providers backed by validated point-in-time frames."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import numpy as np
import pandas as pd

from core.constants import COL_UNIVERSE_ELIGIBLE
from core.invariants import capture_price_frame_invariants
from trading.market_rules import is_st_name

from .pit_primitives import (
    PITDatasetSpec,
    PITContractError,
    assert_panel_preserved,
    frame_identity,
    json_safe,
    normalize_pit_keys,
    parse_pit_dates,
    validate_pit_frame,
)


_FALSE_VALUES = frozenset({"0", "0.0", "false", "no", "off", "n", "inactive", "delisted", "d"})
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

    def _record_positions(self, panel: pd.DataFrame) -> np.ndarray:
        """Align effective intervals once; never scan PIT records per price row/day.

        Canonical record order is also the conflict priority: latest effective
        date, then latest availability. Overlaying only visible interval slices
        preserves that order even for late publications or overlapping records.
        """
        if not isinstance(panel, pd.DataFrame):
            raise PITContractError("PIT panel must be a pandas.DataFrame")
        keys = list(self.spec.key_columns)
        missing = sorted({"trade_date", *keys} - set(panel.columns), key=str.casefold)
        if missing:
            raise PITContractError(f"PIT panel is missing columns: {missing}")
        query = pd.DataFrame({
            column: normalize_pit_keys(panel[column], column=column, source=self.source).to_numpy()
            for column in keys
        })
        dates = parse_pit_dates(
            panel["trade_date"], source=self.source, column="trade_date", allow_missing=False,
        ).to_numpy(dtype="datetime64[ns]")
        positions = np.full(len(panel), -1, dtype=np.int64)
        starts = self.frame[self.spec.effective_from_column].to_numpy(dtype="datetime64[ns]")
        available = self.frame[self.spec.available_at_column].to_numpy(dtype="datetime64[ns]")
        ends = self.frame[self.spec.effective_to_column].to_numpy(dtype="datetime64[ns]")
        record_groups = self.frame.groupby(keys, sort=False).indices
        for key, rows in query.groupby(keys, sort=False).indices.items():
            rows = np.asarray(rows, dtype=np.int64)
            rows = rows[np.argsort(dates[rows], kind="stable")]
            row_dates = dates[rows]
            for record in record_groups.get(key, ()):
                left = int(np.searchsorted(row_dates, max(starts[record], available[record]), side="left"))
                right = len(rows) if np.isnat(ends[record]) else int(
                    np.searchsorted(row_dates, ends[record], side="right")
                )
                positions[rows[left:right]] = record
        return positions

    def records_as_of(self, trade_date: Any, *, key: Any | None = None) -> pd.DataFrame:
        keys = list(self.spec.key_columns)
        query = self.frame[keys].drop_duplicates().copy()
        if key is not None:
            query = pd.DataFrame([self._key_tuple(key)], columns=keys)
        query["trade_date"] = self._date(trade_date)
        positions = self._record_positions(query)
        return self.frame.iloc[positions[positions >= 0]].copy()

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
        positions = self._record_positions(panel)
        missing_rows = int(np.count_nonzero(positions < 0))
        if missing_rows and self.spec.required:
            raise PITContractError(
                f"required PIT dataset {self.spec.name!r} has no record for {missing_rows} panel rows"
            )
        out = panel.copy()
        records = self.frame.reindex(positions)
        for column in self.spec.value_columns:
            out[column] = records[column].to_numpy()
        if available_at_output_col:
            out[available_at_output_col] = records[self.spec.available_at_column].to_numpy()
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
    """Resolve historical eligibility while preserving execution quote rows."""

    def candidate_codes(
        self,
        *,
        stock_codes: Iterable[object] | None = None,
        prefixes: Iterable[object] = (),
        exclude_bj: bool = False,
    ) -> tuple[str, ...]:
        """Return the load set; time-varying membership/ST is NOT a code filter."""
        allowed = None if stock_codes is None else {self._key_tuple(code)[0] for code in stock_codes}
        prefix_values = tuple(sorted(
            {str(value).strip().upper() for value in prefixes if str(value).strip()},
            key=str.casefold,
        ))
        codes = self.frame[self.spec.key_columns[0]].drop_duplicates()
        return tuple(sorted((
            code for code in codes
            if (allowed is None or code in allowed)
            and (not prefix_values or code.startswith(prefix_values))
            and (not exclude_bj or "BJ" not in code)
        ), key=str.casefold))

    def _eligible_mask(
        self, records: pd.DataFrame, *,
        stock_codes: Iterable[object] | None, exclude_st: bool,
    ) -> pd.Series:
        code_column = self.spec.key_columns[0]
        active = records[code_column].notna()
        if stock_codes is not None:
            active &= records[code_column].isin({self._key_tuple(code)[0] for code in stock_codes})
        member_column = next(
            (column for column in ("is_member", "active", "listed") if column in records.columns),
            None,
        )
        if member_column is not None:
            membership = records[member_column].astype("string").str.strip().str.casefold()
            active &= membership.notna() & ~membership.isin(_FALSE_VALUES | {""})
        if exclude_st:
            name_column = next((column for column in ("stock_name", "name") if column in records.columns), None)
            if name_column is None:
                raise PITContractError("exclude_st requires historical stock_name/name in the PIT universe")
            names = records[name_column]
            missing = names.isna() | names.astype("string").str.strip().eq("")
            if bool((active & missing).any()):
                raise PITContractError("exclude_st requires a historical name for every active PIT record")
            active &= ~names.map(is_st_name)
        return active.astype(bool)

    def annotate_panel(
        self, panel: pd.DataFrame, *,
        stock_codes: Iterable[object] | None = None, exclude_st: bool = False,
    ) -> pd.DataFrame:
        """Attach one aligned eligibility column and historical names, without deleting OHLCV."""
        positions = self._record_positions(panel)
        expected = capture_price_frame_invariants(panel, error_cls=PITContractError)
        if COL_UNIVERSE_ELIGIBLE in panel.columns:
            raise PITContractError(f"PIT output column already exists: {COL_UNIVERSE_ELIGIBLE}")
        records = self.frame.reindex(positions).reset_index(drop=True)
        eligible = self._eligible_mask(records, stock_codes=stock_codes, exclude_st=exclude_st)
        out = panel.copy()
        out[COL_UNIVERSE_ELIGIBLE] = eligible.to_numpy(dtype=bool)
        name_column = next((column for column in ("stock_name", "name") if column in records.columns), None)
        # Never fill historical metadata from today's static stock_basic.
        out["stock_name"] = (
            records[name_column].fillna("").astype(str).to_numpy()
            if name_column is not None else ""
        )
        assert_panel_preserved(expected, out, source="PIT universe annotation")
        return out

    def resolve(
        self, trade_date: Any, *,
        stock_codes: Iterable[object] | None = None, exclude_st: bool = False,
    ) -> PITUniverseResolution:
        records = self.frame_as_of(trade_date, stock_codes=stock_codes, exclude_st=exclude_st)
        return PITUniverseResolution(
            trade_date=self._date(trade_date).strftime("%Y%m%d"),
            stock_codes=tuple(records[self.spec.key_columns[0]]),
            snapshot_identity=self.snapshot_identity,
        )

    def frame_as_of(
        self, trade_date: Any, *,
        stock_codes: Iterable[object] | None = None, exclude_st: bool = False,
    ) -> pd.DataFrame:
        records = self.records_as_of(trade_date)
        eligible = self._eligible_mask(records, stock_codes=stock_codes, exclude_st=exclude_st)
        return records.loc[eligible].sort_values(
            list(self.spec.key_columns), kind="mergesort",
        ).reset_index(drop=True)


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
