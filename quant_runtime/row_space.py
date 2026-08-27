"""Canonical stock/date row identity for one research run."""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Iterable, Mapping

import numpy as np
import pandas as pd

from core.research_identity import stable_hash

from .exceptions import ContractError


def _readonly(values: object, *, dtype: object | None = None) -> np.ndarray:
    array = np.asarray(values, dtype=dtype)
    owned = np.array(array, copy=True)
    owned.setflags(write=False)
    return owned


def _normalize_dates(values: Iterable[object]) -> pd.DatetimeIndex:
    result = pd.to_datetime(list(values), errors="raise")
    if isinstance(result, pd.Series):
        result = result.dt.normalize()
        return pd.DatetimeIndex(result)
    return pd.DatetimeIndex(result).normalize()


@dataclass(frozen=True, slots=True)
class RowSpace:
    """Immutable stock-major layout plus date-major permutations."""

    stock_codes: tuple[str, ...]
    trade_dates: tuple[str, ...]
    asset_id_by_row: np.ndarray
    date_id_by_row: np.ndarray
    asset_offsets: np.ndarray
    date_offsets: np.ndarray
    rows_by_date: np.ndarray
    target_rows_by_horizon: Mapping[int, np.ndarray]
    universe_mask: np.ndarray
    availability_masks: Mapping[str, np.ndarray]
    eligibility_mask: np.ndarray | None = None
    calendar_dates: tuple[str, ...] = ()
    row_by_asset_date: Mapping[tuple[int, int], int] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        n_rows = len(self.asset_id_by_row)
        if len(self.date_id_by_row) != n_rows:
            raise ContractError("asset and date row identities must have equal length")
        if len(self.asset_offsets) != len(self.stock_codes) + 1:
            raise ContractError("asset_offsets length is inconsistent with stock_codes")
        if len(self.date_offsets) != len(self.trade_dates) + 1:
            raise ContractError("date_offsets length is inconsistent with trade_dates")
        if len(self.rows_by_date) != n_rows:
            raise ContractError("rows_by_date must contain every row exactly once")
        for name, value in (
            ("asset_id_by_row", self.asset_id_by_row),
            ("date_id_by_row", self.date_id_by_row),
            ("asset_offsets", self.asset_offsets),
            ("date_offsets", self.date_offsets),
            ("rows_by_date", self.rows_by_date),
            ("universe_mask", self.universe_mask),
        ):
            array = _readonly(value)
            if array.ndim != 1:
                raise ContractError(f"{name} must be one-dimensional")
            if name == "universe_mask" and len(array) != n_rows:
                raise ContractError("universe_mask length is inconsistent with row space")
            object.__setattr__(self, name, array)
        if self.eligibility_mask is not None:
            mask = _readonly(self.eligibility_mask, dtype=bool)
            if len(mask) != n_rows:
                raise ContractError("eligibility_mask length is inconsistent with row space")
            object.__setattr__(self, "eligibility_mask", mask)
        masks = {}
        for name, values in self.availability_masks.items():
            mask = _readonly(values, dtype=bool)
            if len(mask) != n_rows:
                raise ContractError(f"availability mask {name!r} length is inconsistent with row space")
            masks[str(name)] = mask
        object.__setattr__(self, "availability_masks", MappingProxyType(masks))
        target_maps: dict[int, np.ndarray] = {}
        for horizon, values in self.target_rows_by_horizon.items():
            horizon_int = int(horizon)
            if horizon_int <= 0:
                raise ContractError("target horizon must be positive")
            target = _readonly(values, dtype=np.int64)
            if len(target) != n_rows:
                raise ContractError(f"target map {horizon_int} length is inconsistent with row space")
            target_maps[horizon_int] = target
        object.__setattr__(self, "target_rows_by_horizon", MappingProxyType(target_maps))
        object.__setattr__(self, "calendar_dates", tuple(str(value) for value in (self.calendar_dates or self.trade_dates)))
        object.__setattr__(self, "row_by_asset_date", MappingProxyType(dict(self.row_by_asset_date)))

    @property
    def n_rows(self) -> int:
        return len(self.asset_id_by_row)

    @property
    def n_assets(self) -> int:
        return len(self.stock_codes)

    @property
    def n_dates(self) -> int:
        return len(self.trade_dates)

    @classmethod
    def from_frame(
        cls,
        frame: pd.DataFrame,
        *,
        trading_dates: Iterable[object] | None = None,
        universe_mask: Iterable[bool] | None = None,
        availability_masks: Mapping[str, Iterable[bool]] | None = None,
        eligibility_mask: Iterable[bool] | None = None,
    ) -> "RowSpace":
        if not isinstance(frame, pd.DataFrame):
            raise TypeError("RowSpace.from_frame expects a pandas DataFrame")
        required = {"stock_code", "trade_date"}
        missing = sorted(required - set(frame.columns), key=str.casefold)
        if missing:
            raise ContractError(f"row space is missing columns: {missing}")
        work = frame.loc[:, ["stock_code", "trade_date"]].copy()
        work["_source_row"] = np.arange(len(work), dtype=np.int64)
        work["stock_code"] = work["stock_code"].map(lambda value: str(value).strip().upper())
        if bool(work["stock_code"].eq("").any()):
            raise ContractError("stock_code cannot be empty")
        work["trade_date"] = pd.to_datetime(work["trade_date"], errors="raise").dt.normalize()
        work = work.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
        if bool(work.duplicated(["stock_code", "trade_date"]).any()):
            duplicate = work.loc[work.duplicated(["stock_code", "trade_date"], keep=False)].head(5)
            raise ContractError(f"row space contains duplicate asset/date keys: {duplicate.to_dict('records')}")
        codes = tuple(str(value) for value in pd.unique(work["stock_code"]))
        dates_index = pd.DatetimeIndex(sorted(pd.unique(work["trade_date"])))
        date_to_id = {value: index for index, value in enumerate(dates_index)}
        code_to_id = {value: index for index, value in enumerate(codes)}
        asset_ids = work["stock_code"].map(code_to_id).to_numpy(dtype=np.int64)
        date_ids = work["trade_date"].map(date_to_id).to_numpy(dtype=np.int64)
        counts = np.bincount(asset_ids, minlength=len(codes))
        asset_offsets = np.concatenate(([0], np.cumsum(counts, dtype=np.int64)))
        date_rows = [np.flatnonzero(date_ids == date_id) for date_id in range(len(dates_index))]
        date_counts = np.asarray([len(rows) for rows in date_rows], dtype=np.int64)
        rows_by_date = np.concatenate(date_rows) if date_rows else np.empty(0, dtype=np.int64)
        date_offsets = np.concatenate(([0], np.cumsum(date_counts, dtype=np.int64)))
        n_rows = len(work)
        source_order = work["_source_row"].to_numpy(dtype=np.int64)
        if universe_mask is None:
            universe = np.ones(n_rows, dtype=bool)
        else:
            raw_universe = np.asarray(list(universe_mask), dtype=bool)
            if len(raw_universe) != n_rows:
                raise ContractError("universe_mask length must match the input frame")
            universe = raw_universe[source_order]
        if len(universe) != n_rows:
            raise ContractError("universe_mask length must match the input frame")
        masks: dict[str, np.ndarray] = {}
        for name, values in (availability_masks or {}).items():
            raw_values = np.asarray(list(values), dtype=bool)
            if len(raw_values) != n_rows:
                raise ContractError(f"availability mask {name!r} length must match the input frame")
            masks[str(name)] = raw_values[source_order]
        if eligibility_mask is None:
            eligibility = None
        else:
            raw_eligibility = np.asarray(list(eligibility_mask), dtype=bool)
            if len(raw_eligibility) != n_rows:
                raise ContractError("eligibility_mask length must match the input frame")
            eligibility = raw_eligibility[source_order]
        if eligibility is not None and len(eligibility) != n_rows:
            raise ContractError("eligibility_mask length must match the input frame")
        calendar = _normalize_dates(trading_dates) if trading_dates is not None else dates_index
        calendar = pd.DatetimeIndex(sorted(calendar.unique()))
        missing_dates = sorted(set(dates_index) - set(calendar))
        if missing_dates:
            raise ContractError(f"trading calendar does not contain panel dates: {missing_dates[:3]}")
        row_by_asset_date = {
            (int(asset), int(date_id)): int(row)
            for row, (asset, date_id) in enumerate(zip(asset_ids, date_ids, strict=True))
        }
        target_maps: dict[int, np.ndarray] = {}
        for horizon in ():  # Explicitly populated by with_horizons when labels are requested.
            target_maps[horizon] = np.empty(n_rows, dtype=np.int64)
        result = cls(
            stock_codes=codes,
            trade_dates=tuple(value.strftime("%Y-%m-%d") for value in dates_index),
            asset_id_by_row=asset_ids,
            date_id_by_row=date_ids,
            asset_offsets=asset_offsets,
            date_offsets=date_offsets,
            rows_by_date=rows_by_date,
            target_rows_by_horizon=target_maps,
            universe_mask=universe,
            availability_masks=masks,
            eligibility_mask=eligibility,
        )
        return cls(
            stock_codes=result.stock_codes,
            trade_dates=result.trade_dates,
            asset_id_by_row=result.asset_id_by_row,
            date_id_by_row=result.date_id_by_row,
            asset_offsets=result.asset_offsets,
            date_offsets=result.date_offsets,
            rows_by_date=result.rows_by_date,
            target_rows_by_horizon=result.target_rows_by_horizon,
            universe_mask=result.universe_mask,
            availability_masks=result.availability_masks,
            eligibility_mask=result.eligibility_mask,
            calendar_dates=tuple(value.strftime("%Y-%m-%d") for value in calendar),
            row_by_asset_date=row_by_asset_date,
        )

    def with_horizons(self, horizons: Iterable[int]) -> "RowSpace":
        calendar = self.calendar_dates or self.trade_dates
        calendar_index = {date: index for index, date in enumerate(calendar)}
        panel_date_index = {date: index for index, date in enumerate(self.trade_dates)}
        target_maps: dict[int, np.ndarray] = {}
        for raw_horizon in sorted({int(item) for item in horizons}):
            if raw_horizon <= 0:
                raise ContractError("horizon must be positive")
            target = np.full(self.n_rows, -1, dtype=np.int64)
            for row, (asset_id, date_id) in enumerate(
                zip(self.asset_id_by_row, self.date_id_by_row, strict=True)
            ):
                signal_date = self.trade_dates[int(date_id)]
                calendar_position = calendar_index.get(signal_date)
                if calendar_position is None:
                    raise ContractError(f"row date {signal_date} is absent from trading calendar")
                target_position = calendar_position + raw_horizon
                if target_position >= len(calendar):
                    continue
                target_date_id = panel_date_index.get(calendar[target_position])
                if target_date_id is None:
                    continue
                target[row] = self.row_by_asset_date.get((int(asset_id), target_date_id), -1)
            target_maps[raw_horizon] = target
        return RowSpace(
            stock_codes=self.stock_codes,
            trade_dates=self.trade_dates,
            asset_id_by_row=self.asset_id_by_row,
            date_id_by_row=self.date_id_by_row,
            asset_offsets=self.asset_offsets,
            date_offsets=self.date_offsets,
            rows_by_date=self.rows_by_date,
            target_rows_by_horizon=target_maps,
            universe_mask=self.universe_mask,
            availability_masks=self.availability_masks,
            eligibility_mask=self.eligibility_mask,
            calendar_dates=self.calendar_dates,
            row_by_asset_date=self.row_by_asset_date,
        )

    def rows_for_date(self, date_id: int | str) -> np.ndarray:
        if isinstance(date_id, str):
            try:
                date_id = self.trade_dates.index(date_id)
            except ValueError as exc:
                raise ContractError(f"unknown trade date: {date_id}") from exc
        index = int(date_id)
        if index < 0 or index >= self.n_dates:
            raise IndexError(index)
        return self.rows_by_date[self.date_offsets[index] : self.date_offsets[index + 1]]

    def mask_for(self, *availability_fields: str) -> np.ndarray:
        mask = np.array(self.universe_mask, dtype=bool, copy=True)
        if self.eligibility_mask is not None:
            mask &= self.eligibility_mask
        for field_name in availability_fields:
            try:
                mask &= self.availability_masks[field_name]
            except KeyError as exc:
                raise ContractError(f"unknown availability mask: {field_name}") from exc
        mask.setflags(write=False)
        return mask

    def identity(self) -> dict[str, object]:
        return {
            "stock_codes": list(self.stock_codes),
            "trade_dates": list(self.trade_dates),
            "asset_id_by_row_sha256": stable_hash(self.asset_id_by_row.tolist()),
            "date_id_by_row_sha256": stable_hash(self.date_id_by_row.tolist()),
            "universe_mask_sha256": stable_hash(self.universe_mask.astype(int).tolist()),
            "target_horizons": sorted(int(item) for item in self.target_rows_by_horizon),
        }


__all__ = ["RowSpace"]
