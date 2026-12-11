"""Resolve trading-day stock names from effective TuShare name intervals."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.frames.normalizers import parse_local_calendar_dates


def name_conflicts(history: pd.DataFrame) -> list[dict]:
    conflicts = []
    for code, group in history.groupby("stock_code", sort=False):
        rows = list(
            group.sort_values(["start_date", "end_date", "stock_name"], kind="mergesort").itertuples(index=False)
        )
        for position, left in enumerate(rows):
            for right in rows[position + 1 :]:
                if pd.notna(left.end_date) and right.start_date > left.end_date:
                    break
                left_name = None if pd.isna(left.stock_name) else str(left.stock_name)
                right_name = None if pd.isna(right.stock_name) else str(right.stock_name)
                if left_name == right_name:
                    continue
                ends = [end for end in (left.end_date, right.end_date) if pd.notna(end)]
                end = min(ends) if ends else None
                conflicts.append(
                    {
                        "stock_code": str(code),
                        "start_date": right.start_date.strftime("%Y-%m-%d"),
                        "end_date": end.strftime("%Y-%m-%d") if end is not None else None,
                        "names": [left_name, right_name],
                        "source": "tushare.namechange",
                    }
                )
    return conflicts


def normalize_name_history(frame: pd.DataFrame, *, allow_conflicts: bool = False) -> pd.DataFrame:
    required = ["ts_code", "name", "start_date", "end_date"]
    if not set(required).issubset(frame.columns):
        raise DataValidationError("name history lacks stock names or effective dates")
    out = frame.loc[:, required].rename(columns={"ts_code": "stock_code", "name": "stock_name"})
    out["stock_code"] = out["stock_code"].astype("string").str.strip().str.upper()
    out["stock_name"] = out["stock_name"].astype("string").str.strip().replace("", pd.NA)
    for column in ("start_date", "end_date"):
        out[column] = pd.to_datetime(out[column], format="%Y%m%d", errors="coerce")
    if out["start_date"].isna().any() or (out["end_date"] < out["start_date"]).any():
        raise DataValidationError("name history has an invalid effective interval")
    out = (
        out.drop_duplicates()
        .sort_values(["stock_code", "start_date", "end_date", "stock_name"], kind="mergesort")
        .reset_index(drop=True)
    )
    if not allow_conflicts and (conflicts := name_conflicts(out)):
        raise DataValidationError(f"overlapping name history intervals: {conflicts[0]['stock_code']}")
    return out


class HistoricalNames:
    def __init__(self, history: pd.DataFrame):
        self.history = history
        self.groups = {str(code): group for code, group in history.groupby("stock_code", sort=False)}
        self.conflicts = name_conflicts(history)

    def _mask_conflicts(self, out: pd.DataFrame, dates: pd.Series) -> pd.DataFrame:
        for conflict in self.conflicts:
            mask = out["stock_code"].eq(conflict["stock_code"]) & dates.ge(conflict["start_date"])
            if conflict["end_date"] is not None:
                mask &= dates.le(conflict["end_date"])
            out.loc[mask, "stock_name"] = pd.NA
            out.loc[mask, "stock_name_source"] = "tushare.namechange.conflict"
        return out

    def align(self, prices: pd.DataFrame) -> pd.DataFrame:
        out = prices.copy()
        dates = parse_local_calendar_dates(out["trade_date"])
        if len(out) and dates.nunique() == 1:
            date = dates.iloc[0]
            active = (
                self.history.loc[
                    self.history["start_date"].le(date)
                    & (self.history["end_date"].isna() | self.history["end_date"].ge(date))
                ]
                .groupby("stock_code", sort=False)["stock_name"]
                .first()
            )
            out["stock_name"] = pd.array(active.reindex(out["stock_code"]), dtype="string")
            out["stock_name_source"] = "tushare.namechange"
            return self._mask_conflicts(out, dates)
        names = np.full(len(out), None, dtype=object)
        date_values = dates.to_numpy(dtype="datetime64[ns]")
        for code, positions in out.groupby("stock_code", sort=False).indices.items():
            history = self.groups.get(str(code))
            if history is None:
                continue
            positions = np.asarray(positions)
            for record in history.itertuples(index=False):
                valid = date_values[positions] >= np.datetime64(record.start_date, "ns")
                if pd.notna(record.end_date):
                    valid &= date_values[positions] <= np.datetime64(record.end_date, "ns")
                names[positions[valid]] = record.stock_name
        out["stock_name"] = pd.array(names, dtype="string")
        out["stock_name_source"] = "tushare.namechange"
        return self._mask_conflicts(out, dates)
