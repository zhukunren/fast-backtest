"""Canonical stock/date row identity for one research run."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import TYPE_CHECKING, Iterable, Mapping

import numpy as np
import pandas as pd

from core.array_ops import group_index, group_offsets
from core.research_identity import stable_hash

from .exceptions import ContractError

if TYPE_CHECKING:
    from core.panel_storage import PricePanel


def _readonly(values: object, *, dtype: object | None = None) -> np.ndarray:
    array = np.asarray(values, dtype=dtype)
    owned = np.array(array, copy=True)
    owned.setflags(write=False)
    return owned


def _borrow_sealed(values: object, *, dtype: object | None = None) -> np.ndarray:
    if not isinstance(values, np.ndarray) or values.ndim != 1:
        raise ContractError("sealed panel arrays must be one-dimensional NumPy arrays")
    if values.flags.writeable or not values.flags.c_contiguous:
        raise ContractError("sealed panel arrays must be read-only and contiguous")
    if dtype is not None and values.dtype != np.dtype(dtype):
        raise ContractError(f"sealed panel array must use {np.dtype(dtype)} dtype")
    # A bare PricePanel does not own an explicit hot-snapshot lease. Keep the
    # existing detached-copy lifetime for mappings, including ndarray views.
    owner = values
    while owner is not None:
        if isinstance(owner, np.memmap):
            return _readonly(values, dtype=dtype)
        owner = getattr(owner, "base", None)
    return values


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
    _panel_owner: object | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._seal_arrays()

    def _seal_arrays(self, *, borrow: bool = False) -> None:
        seal = _borrow_sealed if borrow else _readonly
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
            array = seal(value)
            if array.ndim != 1:
                raise ContractError(f"{name} must be one-dimensional")
            if name == "universe_mask" and len(array) != n_rows:
                raise ContractError("universe_mask length is inconsistent with row space")
            object.__setattr__(self, name, array)
        if self.eligibility_mask is not None:
            mask = seal(self.eligibility_mask, dtype=bool)
            if len(mask) != n_rows:
                raise ContractError("eligibility_mask length is inconsistent with row space")
            object.__setattr__(self, "eligibility_mask", mask)
        masks = {}
        for name, values in self.availability_masks.items():
            mask = seal(values, dtype=bool)
            if len(mask) != n_rows:
                raise ContractError(f"availability mask {name!r} length is inconsistent with row space")
            masks[str(name)] = mask
        object.__setattr__(self, "availability_masks", MappingProxyType(masks))
        target_maps: dict[int, np.ndarray] = {}
        for horizon, values in self.target_rows_by_horizon.items():
            horizon_int = int(horizon)
            if horizon_int <= 0:
                raise ContractError("target horizon must be positive")
            target = seal(values, dtype=np.int64)
            if len(target) != n_rows:
                raise ContractError(f"target map {horizon_int} length is inconsistent with row space")
            target_maps[horizon_int] = target
        object.__setattr__(self, "target_rows_by_horizon", MappingProxyType(target_maps))
        object.__setattr__(
            self, "calendar_dates", tuple(str(value) for value in (self.calendar_dates or self.trade_dates))
        )
        object.__setattr__(self, "row_by_asset_date", MappingProxyType(dict(self.row_by_asset_date)))

    @classmethod
    def _from_sealed_panel(cls, panel: PricePanel) -> RowSpace:
        """Internal adapter; public construction keeps caller-owned arrays isolated."""
        from core.panel_storage import PricePanel

        if not isinstance(panel, PricePanel):
            raise ContractError("runtime row space requires a sealed PricePanel")
        trade_dates = tuple(str(value) for value in np.datetime_as_string(panel.index.unique_trade_dates, unit="D"))
        eligible = panel.universe_eligible
        if eligible is None:
            eligible = np.ones(panel.row_count, dtype=bool)
            eligible.setflags(write=False)
        arrays = {
            "asset_id_by_row": panel.index.stock_id_by_row,
            "date_id_by_row": panel.index.date_id_by_row,
            "asset_offsets": panel.index.stock_offsets,
            "date_offsets": panel.index.date_offsets,
            "rows_by_date": panel.index.rows_by_date,
            "universe_mask": eligible,
            "eligibility_mask": eligible,
        }
        values = {
            "stock_codes": tuple(panel.index.stock_codes),
            "trade_dates": trade_dates,
            **arrays,
            "target_rows_by_horizon": {},
            "availability_masks": {},
            "calendar_dates": trade_dates,
            "row_by_asset_date": {},
        }
        for name, dtype in (
            ("asset_id_by_row", np.int32),
            ("date_id_by_row", np.int32),
            ("asset_offsets", np.int64),
            ("date_offsets", np.int64),
            ("rows_by_date", np.int64),
            ("universe_mask", np.bool_),
        ):
            if arrays[name].dtype != np.dtype(dtype):
                raise ContractError(f"sealed panel {name} must use {np.dtype(dtype)} dtype")
        result = object.__new__(cls)
        for name, value in values.items():
            object.__setattr__(result, name, value)
        object.__setattr__(result, "_panel_owner", panel)
        result._seal_arrays(borrow=True)
        return result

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
        asset_offsets = group_offsets(asset_ids)
        rows_by_date, date_offsets = group_index(date_ids)
        n_rows = len(work)
        source_order = work["_source_row"].to_numpy(dtype=np.int64)
        if universe_mask is None:
            universe = np.ones(n_rows, dtype=bool)
        else:
            raw_universe = np.asarray(list(universe_mask), dtype=bool)
            if len(raw_universe) != n_rows:
                raise ContractError("universe_mask length must match the input frame")
            universe = raw_universe[source_order]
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
        calendar = _normalize_dates(trading_dates) if trading_dates is not None else dates_index
        calendar = pd.DatetimeIndex(sorted(calendar.unique()))
        missing_dates = sorted(set(dates_index) - set(calendar))
        if missing_dates:
            raise ContractError(f"trading calendar does not contain panel dates: {missing_dates[:3]}")
        row_by_asset_date = {
            (int(asset), int(date_id)): int(row)
            for row, (asset, date_id) in enumerate(zip(asset_ids, date_ids, strict=True))
        }
        return cls(
            stock_codes=codes,
            trade_dates=tuple(value.strftime("%Y-%m-%d") for value in dates_index),
            asset_id_by_row=asset_ids,
            date_id_by_row=date_ids,
            asset_offsets=asset_offsets,
            date_offsets=date_offsets,
            rows_by_date=rows_by_date,
            target_rows_by_horizon={},
            universe_mask=universe,
            availability_masks=masks,
            eligibility_mask=eligibility,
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
            for row, (asset_id, date_id) in enumerate(zip(self.asset_id_by_row, self.date_id_by_row, strict=True)):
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
        return replace(self, target_rows_by_horizon=target_maps)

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
