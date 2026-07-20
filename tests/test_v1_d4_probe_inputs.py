from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from tools import v1_d4_probe_inputs


def test_fixed_local_prices_are_sorted_and_release_isolated(tmp_path: Path) -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2025-01-03", "2025-01-02", "2025-01-02"]),
            "stock_code": ["300001.SZ", "300001.SZ", "300002.SZ"],
            "open": [2.0, 1.0, 3.0],
            "high": [2.1, 1.1, 3.1],
            "low": [1.9, 0.9, 2.9],
            "close": [2.0, 1.0, 3.0],
            "volume": [20.0, 10.0, 30.0],
        }
    )
    args = SimpleNamespace(
        run_output_root=str(tmp_path / "release"),
        stock_codes="300002.SZ,300001.SZ",
    )

    frames = v1_d4_probe_inputs.prepare_fixed_local_prices(args, panel)

    assert list(frames) == ["300001.SZ", "300002.SZ"]
    assert frames["300001.SZ"]["trade_date"].is_monotonic_increasing
    assert (tmp_path / "release" / "local_data" / "prices" / "300001.SZ.csv").is_file()


def test_probe_materializes_sorted_panel_backed_trade_calendar(tmp_path: Path) -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2025-01-03", "2025-01-02", "2025-01-03", "2025-01-06"]
            )
        }
    )
    args = SimpleNamespace(run_output_root=str(tmp_path / "release"))

    snapshot = v1_d4_probe_inputs.prepare_local_trade_calendar(args, panel)

    path = tmp_path / "release" / "local_data" / "trade_calendar.csv"
    assert pd.read_csv(path)["cal_date"].astype(str).tolist() == [
        "20250102",
        "20250103",
        "20250106",
    ]
    assert snapshot["source"] == "panel_trade_dates"
    assert snapshot["frame"]["row_count"] == 3
    assert snapshot["file_sha256"] == v1_d4_probe_inputs._sha256_file(path)
