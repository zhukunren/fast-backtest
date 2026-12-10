"""Deterministic namechange intervals; raw historical names never use today's catalog."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError

NAME_TIME_POLICY = "date_only_announcement_visible_next_calendar_day_v1"


def name_conflicts(history: pd.DataFrame) -> list[dict]:
    conflicts = []
    for code, group in history.groupby("stock_code", sort=False):
        rows = list(group.sort_values(["start_date", "ann_date"], kind="mergesort").itertuples(index=False))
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
    required = {"ts_code", "name", "start_date", "end_date", "ann_date"}
    if not required.issubset(frame.columns):
        raise DataValidationError("name history lacks effective or announcement dates")
    out = frame.copy().rename(columns={"ts_code": "stock_code", "name": "stock_name"})
    out["stock_code"] = out["stock_code"].astype("string").str.strip().str.upper()
    out["stock_name"] = out["stock_name"].astype("string").str.strip().replace("", pd.NA)
    for column in ("start_date", "end_date", "ann_date"):
        out[column] = pd.to_datetime(out[column], format="%Y%m%d", errors="coerce")
    if out["start_date"].isna().any() or (out["end_date"] < out["start_date"]).any():
        raise DataValidationError("name history has an invalid effective interval")
    out = (
        out.drop_duplicates()
        .sort_values(["stock_code", "start_date", "ann_date"], kind="mergesort")
        .reset_index(drop=True)
    )
    conflicts = name_conflicts(out)
    if conflicts and not allow_conflicts:
        raise DataValidationError(f"overlapping name history intervals: {conflicts[0]['stock_code']}")
    # A date-only announcement does not establish availability before that day's open.
    out["available_at"] = out["ann_date"] + pd.Timedelta(days=1)
    out["name_source"] = "tushare.namechange"
    return out


class HistoricalNames:
    def __init__(self, history: pd.DataFrame):
        self.history = history
        self.groups = {str(code): group for code, group in history.groupby("stock_code", sort=False)}
        self.conflicts = name_conflicts(history)

    def _mask_conflicts(self, out: pd.DataFrame) -> pd.DataFrame:
        for conflict in self.conflicts:
            mask = out["stock_code"].eq(conflict["stock_code"]) & pd.to_datetime(out["trade_date"]).ge(
                conflict["start_date"]
            )
            if conflict["end_date"] is not None:
                mask &= pd.to_datetime(out["trade_date"]).le(conflict["end_date"])
            out.loc[mask, "stock_name"] = pd.NA
            out.loc[mask, "stock_name_available_at"] = pd.NaT
            out.loc[mask, "stock_name_source"] = "tushare.namechange.conflict"
        return out

    def align(self, prices: pd.DataFrame) -> pd.DataFrame:
        out = prices.copy()
        dates = pd.to_datetime(out["trade_date"], format="mixed")
        if len(out) and dates.nunique() == 1:
            date = dates.iloc[0]
            active = (
                self.history.loc[
                    self.history["start_date"].le(date)
                    & (self.history["end_date"].isna() | self.history["end_date"].ge(date))
                ]
                .groupby("stock_code", sort=False)
                .agg(stock_name=("stock_name", "first"), available_at=("available_at", "min"))
            )
            aligned = active.reindex(out["stock_code"])
            out["stock_name"] = pd.array(aligned["stock_name"].to_numpy(), dtype="string")
            out["stock_name_available_at"] = aligned["available_at"].to_numpy()
            out["stock_name_source"] = "tushare.namechange"
            return self._mask_conflicts(out)
        names = np.full(len(out), None, dtype=object)
        available = np.full(len(out), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
        dates = pd.to_datetime(out["trade_date"], format="mixed").to_numpy(dtype="datetime64[ns]")
        for code, positions in out.groupby("stock_code", sort=False).indices.items():
            history = self.groups.get(str(code))
            if history is None:
                continue
            positions = np.asarray(positions)
            for record in history.itertuples(index=False):
                valid = dates[positions] >= np.datetime64(record.start_date, "ns")
                if pd.notna(record.end_date):
                    valid &= dates[positions] <= np.datetime64(record.end_date, "ns")
                selected = positions[valid]
                names[selected] = record.stock_name
                if pd.notna(record.available_at):
                    supplied = np.datetime64(record.available_at, "ns")
                    current = available[selected]
                    available[selected] = np.where(np.isnat(current) | (supplied < current), supplied, current)
        out["stock_name"] = pd.array(names, dtype="string")
        out["stock_name_available_at"] = available
        out["stock_name_source"] = "tushare.namechange"
        return self._mask_conflicts(out)
