from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from core.exceptions import DataValidationError
from data.panel_contract import BASE_PANEL_COLUMNS, PanelContract


def _manifest(path: Path, **changes: object) -> None:
    payload: dict[str, object] = {
        "rows": 2,
        "stocks": 1,
        "min_trade_date": "2024-01-02",
        "max_trade_date": "2024-01-03",
        "duplicate_keys": 0,
        "columns": list(BASE_PANEL_COLUMNS),
    }
    payload.update(changes)
    path.with_suffix(".manifest.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )


def test_panel_contract_owns_sorted_identity_and_incomplete_ohlcv_policy() -> None:
    panel = PanelContract()
    raw = pd.DataFrame(
        {
            "trade_date": ["20240103", "20240102", "20240102"],
            "ts_code": ["bbb.sz", "AAA.SZ", "BBB.SZ"],
            "open": ["2.0", "1.0", None],
            "high": ["2.1", "1.1", "1.2"],
            "low": ["1.9", "0.9", "0.8"],
            "close": ["2.0", "1.0", "0.9"],
            "vol": ["20", "10", "9"],
        }
    )

    out = panel.normalize_frame(raw)

    assert out[["stock_code", "trade_date"]].to_dict(orient="records") == [
        {"stock_code": "AAA.SZ", "trade_date": pd.Timestamp("2024-01-02")},
        {"stock_code": "BBB.SZ", "trade_date": pd.Timestamp("2024-01-03")},
    ]
    assert out["volume"].tolist() == [10, 20]
    assert out.attrs["_sorted_stock_code_trade_date"] is True
    diagnostic = out.attrs["incomplete_ohlcv_diagnostic"]
    assert diagnostic["input_rows"] == 3
    assert diagnostic["kept_rows"] == 2
    assert diagnostic["dropped_rows"] == 1


def test_panel_contract_manifest_owner_fails_closed_and_filters(tmp_path: Path) -> None:
    panel = PanelContract()
    panel_path = tmp_path / "panel.parquet"
    panel_path.touch()
    _manifest(panel_path, duplicate_keys=1)

    with pytest.raises(DataValidationError, match="重复主键"):
        panel.validate_manifest(
            panel_path,
            start_date="20240102",
            end_date="20240103",
            required_columns=list(BASE_PANEL_COLUMNS),
        )

    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
        }
    )
    filtered = panel.filter_frame(
        frame,
        stock_codes=["BBB.SZ"],
        start_date="20240103",
        end_date="20240103",
    )
    assert filtered[["stock_code", "trade_date"]].to_dict(orient="records") == [
        {"stock_code": "BBB.SZ", "trade_date": pd.Timestamp("2024-01-03")}
    ]
