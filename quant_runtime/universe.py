"""Static snapshot universe provider and evidence contract."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Iterable

import numpy as np
import pandas as pd

from .contracts import UniverseEvidence
from .exceptions import ContractError


def _canonical_codes(values: Iterable[object]) -> tuple[str, ...]:
    return tuple(sorted({str(value).strip().upper() for value in values if str(value).strip()}, key=str.casefold))


def _sha_text(values: Iterable[str]) -> str:
    payload = "\n".join(values).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class UniverseMask:
    mask: np.ndarray
    evidence: UniverseEvidence

    def __post_init__(self) -> None:
        array = np.array(self.mask, dtype=bool, copy=True)
        array.setflags(write=False)
        object.__setattr__(self, "mask", array)
        if not isinstance(self.evidence, UniverseEvidence):
            raise TypeError("evidence must be UniverseEvidence")


class StaticSnapshotUniverseProvider:
    """Only-universe provider currently allowed by the candidate runtime."""

    def __init__(
        self,
        snapshot: pd.DataFrame | Iterable[object],
        *,
        snapshot_hash: str = "",
        code_prefixes: Iterable[object] = (),
    ) -> None:
        self._snapshot_hash_override = str(snapshot_hash or "").strip()
        self._snapshot_frame: pd.DataFrame | None
        if isinstance(snapshot, pd.DataFrame):
            frame = snapshot.copy()
            code_column = "stock_code" if "stock_code" in frame.columns else "ts_code"
            if code_column not in frame.columns:
                raise ContractError("static universe snapshot needs stock_code or ts_code")
            frame["stock_code"] = frame[code_column].map(lambda value: str(value).strip().upper())
            self._snapshot_frame = frame
            codes = frame["stock_code"].tolist()
        else:
            self._snapshot_frame = None
            codes = list(snapshot)
        self.stock_codes = _canonical_codes(codes)
        self.code_prefixes = tuple(sorted({str(item).strip().upper() for item in code_prefixes if str(item).strip()}, key=str.casefold))
        if not self.stock_codes:
            raise ContractError("static universe snapshot cannot be empty")
        self.stock_code_list_sha256 = _sha_text(self.stock_codes)
        if self._snapshot_hash_override:
            self.stock_snapshot_sha256 = self._snapshot_hash_override
        elif self._snapshot_frame is None:
            self.stock_snapshot_sha256 = self.stock_code_list_sha256
        else:
            canonical = self._snapshot_frame.sort_values(
                list(self._snapshot_frame.columns), kind="mergesort"
            ).to_json(orient="records", date_format="iso", date_unit="ns")
            self.stock_snapshot_sha256 = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def resolve(
        self,
        row_space: object,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> UniverseMask:
        stock_codes = tuple(getattr(row_space, "stock_codes", ()))
        trade_dates = pd.to_datetime(tuple(getattr(row_space, "trade_dates", ())))
        allowed = set(self.stock_codes)
        listing_window_filtered = False
        fields_source = ""
        listing_by_code: dict[str, tuple[pd.Timestamp | None, pd.Timestamp | None]] = {}
        if self._snapshot_frame is not None:
            frame = self._snapshot_frame
            list_col = next((name for name in ("list_date", "list_dt", "ipo_date") if name in frame), None)
            delist_col = next((name for name in ("delist_date", "delist_dt") if name in frame), None)
            if list_col or delist_col:
                listing_window_filtered = True
                fields_source = ",".join(name for name in (list_col, delist_col) if name)
                for record in frame.to_dict("records"):
                    code = str(record.get("stock_code", "")).strip().upper()
                    listed = pd.to_datetime(record.get(list_col), errors="coerce") if list_col else None
                    delisted = pd.to_datetime(record.get(delist_col), errors="coerce") if delist_col else None
                    listing_by_code[code] = (
                        None if listed is None or pd.isna(listed) else listed.normalize(),
                        None if delisted is None or pd.isna(delisted) else delisted.normalize(),
                    )
        mask = np.zeros(int(getattr(row_space, "n_rows", 0)), dtype=bool)
        start = pd.to_datetime(start_date).normalize() if start_date else None
        end = pd.to_datetime(end_date).normalize() if end_date else None
        for row, asset_id in enumerate(getattr(row_space, "asset_id_by_row")):
            code = stock_codes[int(asset_id)]
            if code not in allowed:
                continue
            if self.code_prefixes and not code.startswith(self.code_prefixes):
                continue
            if listing_window_filtered:
                listed, delisted = listing_by_code.get(code, (None, None))
                date = trade_dates[row]
                if listed is not None and date < listed:
                    continue
                if delisted is not None and date > delisted:
                    continue
            if start is not None and trade_dates[row] < start:
                continue
            if end is not None and trade_dates[row] > end:
                continue
            mask[row] = True
        evidence = UniverseEvidence(
            stock_snapshot_sha256=self.stock_snapshot_sha256,
            stock_code_list_sha256=self.stock_code_list_sha256,
            listing_window_filtered=listing_window_filtered,
            listing_fields_source=fields_source,
        )
        return UniverseMask(mask=mask, evidence=evidence)


__all__ = ["StaticSnapshotUniverseProvider", "UniverseMask"]
