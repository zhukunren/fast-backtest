"""Minimal panel projection for Engine V3 tabular datasets."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterator

from .loader import TabularDataset


@dataclass(frozen=True, slots=True)
class TabularPanel:
    dataset_id: str
    fields: tuple[str, ...]
    trade_dates: tuple[str, ...]
    rows: tuple[dict[str, Any], ...]
    date_field: str
    asset_field: str

    def iter_days(self) -> Iterator[tuple[str, tuple[dict[str, Any], ...]]]:
        current_date = ""
        bucket: list[dict[str, Any]] = []
        for row in self.rows:
            trade_date = str(row[self.date_field])
            if current_date and trade_date != current_date:
                yield current_date, tuple(bucket)
                bucket = []
            current_date = trade_date
            bucket.append(dict(row))
        if current_date:
            yield current_date, tuple(bucket)


def build_tabular_panel(
    dataset: TabularDataset,
    *,
    date_field: str = "trade_date",
    asset_field: str = "stock_code",
) -> TabularPanel:
    if date_field not in dataset.fields:
        raise ValueError(f"dataset {dataset.dataset_id} is missing date field: {date_field}")
    if asset_field not in dataset.fields:
        raise ValueError(f"dataset {dataset.dataset_id} is missing asset field: {asset_field}")
    normalized_rows = [dict(row) for row in dataset.rows]
    normalized_rows.sort(key=lambda row: (str(row.get(date_field) or ""), str(row.get(asset_field) or "")))
    trade_dates: list[str] = []
    last_trade_date = ""
    for row in normalized_rows:
        trade_date = str(row.get(date_field) or "").strip()
        asset_value = str(row.get(asset_field) or "").strip()
        if not trade_date:
            raise ValueError(f"dataset {dataset.dataset_id} contains a row without {date_field}")
        if not asset_value:
            raise ValueError(f"dataset {dataset.dataset_id} contains a row without {asset_field}")
        row[date_field] = trade_date
        row[asset_field] = asset_value
        if trade_date != last_trade_date:
            trade_dates.append(trade_date)
            last_trade_date = trade_date
    return TabularPanel(
        dataset_id=dataset.dataset_id,
        fields=dataset.fields,
        trade_dates=tuple(trade_dates),
        rows=tuple(normalized_rows),
        date_field=date_field,
        asset_field=asset_field,
    )
