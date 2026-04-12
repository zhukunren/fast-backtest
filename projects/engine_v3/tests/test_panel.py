from __future__ import annotations

import pytest

from engine_v3.data import TabularDataset, build_tabular_panel


def test_build_tabular_panel_sorts_rows_by_trade_date_and_stock() -> None:
    dataset = TabularDataset(
        dataset_id="panel_fixture",
        fields=("trade_date", "stock_code", "score"),
        rows=(
            {"trade_date": "20260103", "stock_code": "BBB", "score": 2.0},
            {"trade_date": "20260102", "stock_code": "CCC", "score": 1.0},
            {"trade_date": "20260102", "stock_code": "AAA", "score": 3.0},
        ),
    )

    panel = build_tabular_panel(dataset)
    days = list(panel.iter_days())

    assert panel.trade_dates == ("20260102", "20260103")
    assert days[0][0] == "20260102"
    assert [row["stock_code"] for row in days[0][1]] == ["AAA", "CCC"]
    assert [row["stock_code"] for row in days[1][1]] == ["BBB"]


def test_build_tabular_panel_rejects_missing_asset_field() -> None:
    dataset = TabularDataset(
        dataset_id="bad_panel",
        fields=("trade_date", "score"),
        rows=({"trade_date": "20260102", "score": 1.0},),
    )

    with pytest.raises(ValueError):
        build_tabular_panel(dataset)
