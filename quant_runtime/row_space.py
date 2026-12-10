"""Canonical stock/date row identity for one research run."""

from __future__ import annotations

import mmap
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Iterable, Mapping, cast

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.panel.storage import PanelIndex, PricePanel, _has_readonly_storage, _readonly_input, array_identity_hash
from core.research_identity import stable_hash

from .exceptions import ContractError


def _readonly(values: object, *, dtype: object | None = None) -> np.ndarray:
    array = np.asarray(values, dtype=dtype)
    owned = np.array(array, copy=True)
    owned.setflags(write=False)
    return owned


def _without_external_mapping(values: np.ndarray) -> np.ndarray:
    """Detach storage that can be unmapped independently of the RowSpace."""
    backing: object = values
    while isinstance(backing, (np.ndarray, memoryview)):
        if isinstance(backing, np.memmap):
            break
        backing = backing.base if isinstance(backing, np.ndarray) else backing.obj
    if isinstance(backing, (np.memmap, mmap.mmap)):
        if not _has_readonly_storage(values) or values.ndim != 1 or not values.flags.c_contiguous:
            raise ContractError("mapped row-space storage must be sealed and contiguous")
        return _readonly(values)
    return values


def _unleased_row_layout(index: PanelIndex) -> PanelIndex:
    cached = index._memo.get("unleased_row_space_layout")
    if cached is not None:
        return cast(PanelIndex, cached)
    copies = {}
    for name in (
        "stock_id_by_row",
        "stock_offsets",
        "trade_dates",
        "date_id_by_row",
        "rows_by_date",
        "date_offsets",
        "next_row_by_row",
    ):
        column = getattr(index, name)
        owned = _without_external_mapping(column)
        if owned is not column:
            copies[name] = owned
    if not copies:
        return index
    return cast(PanelIndex, index._memo.setdefault("unleased_row_space_layout", replace(index, **copies)))


def _normalize_dates(values: Iterable[object]) -> pd.DatetimeIndex:
    result = pd.to_datetime(list(values), errors="raise")
    if isinstance(result, pd.Series):
        result = result.dt.normalize()
        return pd.DatetimeIndex(result)
    return pd.DatetimeIndex(result).normalize()


class _AssetDateRows(Mapping[tuple[int, int], int]):
    """Read-only lookup over the canonical index, without one dict entry per row."""

    def __init__(self, layout: PanelIndex) -> None:
        self._layout = layout

    def __len__(self) -> int:
        return self._layout.row_count

    def __iter__(self) -> Iterator[tuple[int, int]]:
        return (
            (int(asset), int(date))
            for asset, date in zip(self._layout.stock_id_by_row, self._layout.date_id_by_row, strict=True)
        )

    def __getitem__(self, key: tuple[int, int]) -> int:
        asset, date = key
        if asset < 0 or asset >= len(self._layout.stock_codes):
            raise KeyError(key)
        start, stop = self._layout.stock_offsets[asset : asset + 2]
        dates = self._layout.date_id_by_row[int(start) : int(stop)]
        offset = int(np.searchsorted(dates, date))
        if offset >= len(dates) or int(dates[offset]) != date:
            raise KeyError(key)
        return int(start) + offset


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
    _layout: PanelIndex | None = field(default=None, repr=False, compare=False)
    _identity_cache: Mapping[str, object] | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "stock_codes", tuple(self.stock_codes))
        object.__setattr__(self, "trade_dates", tuple(self.trade_dates))
        n_rows = len(self.asset_id_by_row)
        if len(self.date_id_by_row) != n_rows:
            raise ContractError("asset and date row identities must have equal length")
        if len(self.asset_offsets) != len(self.stock_codes) + 1:
            raise ContractError("asset_offsets length is inconsistent with stock_codes")
        if len(self.date_offsets) != len(self.trade_dates) + 1:
            raise ContractError("date_offsets length is inconsistent with trade_dates")
        if len(self.rows_by_date) != n_rows:
            raise ContractError("rows_by_date must contain every row exactly once")
        layout_fields = {
            "asset_id_by_row": "stock_id_by_row",
            "date_id_by_row": "date_id_by_row",
            "asset_offsets": "stock_offsets",
            "date_offsets": "date_offsets",
            "rows_by_date": "rows_by_date",
        }
        if self._layout is not None:
            if self.stock_codes != self._layout.stock_codes:
                raise ContractError("RowSpace stock codes do not match its sealed layout")
            expected_dates = tuple(np.datetime_as_string(self._layout.unique_trade_dates, unit="D"))
            if self.trade_dates != expected_dates:
                raise ContractError("RowSpace dates do not match its sealed layout")
        for name, value in (
            ("asset_id_by_row", self.asset_id_by_row),
            ("date_id_by_row", self.date_id_by_row),
            ("asset_offsets", self.asset_offsets),
            ("date_offsets", self.date_offsets),
            ("rows_by_date", self.rows_by_date),
            ("universe_mask", self.universe_mask),
        ):
            if self._layout is not None and name in layout_fields:
                array = getattr(self._layout, layout_fields[name])
                if value is not array or not _has_readonly_storage(array):
                    raise ContractError(f"{name} does not borrow the sealed layout")
            else:
                raw = np.asarray(value)
                if raw.ndim != 1:
                    raise ContractError(f"{name} must be one-dimensional")
                if self._layout is None:
                    array = _readonly(value)
                else:
                    array = raw if _has_readonly_storage(raw) else _readonly_input(raw)
            if array.ndim != 1:
                raise ContractError(f"{name} must be one-dimensional")
            if name == "universe_mask" and len(array) != n_rows:
                raise ContractError("universe_mask length is inconsistent with row space")
            object.__setattr__(self, name, array)
        if self.eligibility_mask is not None:
            mask = self._freeze_vector(self.eligibility_mask, dtype=bool)
            if mask.ndim != 1 or len(mask) != n_rows:
                raise ContractError("eligibility_mask length is inconsistent with row space")
            object.__setattr__(self, "eligibility_mask", mask)
        masks = {}
        for name, values in self.availability_masks.items():
            mask = self._freeze_vector(values, dtype=bool)
            if mask.ndim != 1 or len(mask) != n_rows:
                raise ContractError(f"availability mask {name!r} length is inconsistent with row space")
            masks[str(name)] = mask
        object.__setattr__(self, "availability_masks", MappingProxyType(masks))
        target_maps: dict[int, np.ndarray] = {}
        for horizon, values in self.target_rows_by_horizon.items():
            horizon_int = int(horizon)
            if horizon_int <= 0:
                raise ContractError("target horizon must be positive")
            target = self._freeze_vector(values, dtype=np.int64)
            if target.ndim != 1 or len(target) != n_rows:
                raise ContractError(f"target map {horizon_int} length is inconsistent with row space")
            target_maps[horizon_int] = target
        object.__setattr__(self, "target_rows_by_horizon", MappingProxyType(target_maps))
        object.__setattr__(
            self, "calendar_dates", tuple(str(value) for value in (self.calendar_dates or self.trade_dates))
        )
        lookup = self.row_by_asset_date
        if self._layout is not None and not lookup:
            lookup = _AssetDateRows(self._layout)
        elif not isinstance(lookup, _AssetDateRows):
            lookup = MappingProxyType(dict(lookup))
        object.__setattr__(self, "row_by_asset_date", lookup)

    def _freeze_vector(self, values: object, *, dtype: object) -> np.ndarray:
        if self._layout is None:
            return _readonly(values, dtype=dtype)
        array = np.asarray(values, dtype=dtype)
        if array.ndim != 1:
            raise ContractError("row-space masks and target maps must be one-dimensional")
        return array if _has_readonly_storage(array) else _readonly_input(array)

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
    def _from_layout(
        cls,
        layout: PanelIndex,
        *,
        universe: np.ndarray,
        availability: Mapping[str, np.ndarray],
        eligibility: np.ndarray | None,
        calendar_dates: tuple[str, ...] = (),
    ) -> "RowSpace":
        dates = tuple(str(value) for value in np.datetime_as_string(layout.unique_trade_dates, unit="D"))
        return cls(
            stock_codes=layout.stock_codes,
            trade_dates=dates,
            asset_id_by_row=layout.stock_id_by_row,
            date_id_by_row=layout.date_id_by_row,
            asset_offsets=layout.stock_offsets,
            date_offsets=layout.date_offsets,
            rows_by_date=layout.rows_by_date,
            target_rows_by_horizon={},
            universe_mask=universe,
            availability_masks=availability,
            eligibility_mask=eligibility,
            calendar_dates=calendar_dates or dates,
            _layout=layout,
        )

    @classmethod
    def from_panel(cls, panel: PricePanel) -> "RowSpace":
        """Reuse the sealed panel's layout and its default PIT mask for the run."""
        if not isinstance(panel, PricePanel):
            raise TypeError("RowSpace.from_panel requires PricePanel")
        cached = panel._row_space_cache.get("default")
        if cached is not None:
            return cast(RowSpace, cached)
        eligible = panel.universe_eligible
        if eligible is None:
            available = np.array(True, dtype=bool)
            available.setflags(write=False)
            eligible = np.broadcast_to(available, (panel.row_count,))
        else:
            eligible = _without_external_mapping(eligible)
        result = cls._from_layout(
            _unleased_row_layout(panel.index), universe=eligible, availability={}, eligibility=eligible
        )
        return cast(RowSpace, panel._row_space_cache.setdefault("default", result))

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
        try:
            layout = PanelIndex.build(
                work["stock_code"].to_numpy(),
                work["trade_date"].to_numpy(),
                assume_normalized=True,
                id_dtype=np.dtype(np.int64),
            )
        except DataValidationError as exc:
            raise ContractError(str(exc)) from exc
        dates_index = pd.DatetimeIndex(layout.unique_trade_dates)
        n_rows = len(work)
        source_order = work["_source_row"].to_numpy(dtype=np.int64)
        if universe_mask is None:
            universe: np.ndarray = np.ones(n_rows, dtype=bool)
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
        for array in (universe, eligibility, *masks.values()):
            if array is not None:
                array.setflags(write=False)
        return cls._from_layout(
            layout,
            universe=universe,
            availability=masks,
            eligibility=eligibility,
            calendar_dates=tuple(value.strftime("%Y-%m-%d") for value in calendar),
        )

    def with_horizons(self, horizons: Iterable[int]) -> "RowSpace":
        calendar = self.calendar_dates or self.trade_dates
        calendar_index = {date: index for index, date in enumerate(calendar)}
        panel_date_index = {date: index for index, date in enumerate(self.trade_dates)}
        missing_dates = sorted(set(self.trade_dates) - set(calendar), key=str.casefold)
        if missing_dates:
            raise ContractError(f"row date {missing_dates[0]} is absent from trading calendar")
        positions = np.asarray([calendar_index[date] for date in self.trade_dates], dtype=np.int64)
        calendar_to_panel = np.asarray([panel_date_index.get(date, -1) for date in calendar], dtype=np.int64)
        date_count = max(1, self.n_dates)
        asset_keys: np.ndarray = self.asset_id_by_row.astype(np.int64) * date_count
        row_keys = asset_keys + self.date_id_by_row
        target_maps: dict[int, np.ndarray] = {}
        for raw_horizon in sorted({int(item) for item in horizons}):
            if raw_horizon <= 0:
                raise ContractError("horizon must be positive")
            target: np.ndarray = np.full(self.n_rows, -1, dtype=np.int64)
            if raw_horizon >= len(calendar):
                target.setflags(write=False)
                target_maps[raw_horizon] = target
                continue
            target_positions = positions + raw_horizon
            dates: np.ndarray = np.full(self.n_dates, -1, dtype=np.int64)
            available = target_positions < len(calendar)
            dates[available] = calendar_to_panel[target_positions[available]]
            desired_dates = dates[self.date_id_by_row]
            desired_keys = asset_keys + desired_dates
            rows = np.asarray(np.searchsorted(row_keys, desired_keys), dtype=np.int64)
            valid = (desired_dates >= 0) & (rows < self.n_rows)
            candidates = np.flatnonzero(valid)
            matched = candidates[row_keys[rows[candidates]] == desired_keys[candidates]]
            target[matched] = rows[matched]
            target.setflags(write=False)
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
        if self._identity_cache is None:
            layout_identity = (
                self._layout.identity_hash
                if self._layout is not None
                else stable_hash(
                    {
                        "stock_codes": self.stock_codes,
                        "trade_dates": self.trade_dates,
                        "arrays": {
                            name: array_identity_hash(getattr(self, name))
                            for name in (
                                "asset_id_by_row",
                                "date_id_by_row",
                                "asset_offsets",
                                "date_offsets",
                                "rows_by_date",
                            )
                        },
                    }
                )
            )
            object.__setattr__(
                self,
                "_identity_cache",
                MappingProxyType(
                    {
                        "schema_version": 2,
                        "layout_sha256": layout_identity,
                        "universe_mask_sha256": array_identity_hash(self.universe_mask),
                        "eligibility_mask_sha256": (
                            None if self.eligibility_mask is None else array_identity_hash(self.eligibility_mask)
                        ),
                        "availability_sha256": stable_hash(
                            {name: array_identity_hash(values) for name, values in self.availability_masks.items()}
                        ),
                        "calendar_sha256": stable_hash(self.calendar_dates),
                        "targets_sha256": stable_hash(
                            {
                                str(horizon): array_identity_hash(values)
                                for horizon, values in self.target_rows_by_horizon.items()
                            }
                        ),
                    }
                ),
            )
        return {
            **cast(Mapping[str, object], self._identity_cache),
            "stock_codes": list(self.stock_codes),
            "trade_dates": list(self.trade_dates),
            "target_horizons": sorted(int(item) for item in self.target_rows_by_horizon),
        }


__all__ = ["RowSpace"]
