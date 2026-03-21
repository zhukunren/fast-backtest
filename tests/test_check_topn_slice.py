from __future__ import annotations

import pandas as pd

from tools.check_topn_slice import _build_slice


def test_build_slice_sorts_by_score_desc_then_stock_code(tmp_path):
    path = tmp_path / "merged_signals.csv"
    pd.DataFrame(
        {
            "trade_date": ["2025-05-13", "2025-05-13", "2025-05-13"],
            "stock_code": ["300002.SZ", "300001.SZ", "300003.SZ"],
            "score": [0.5, 0.8, 0.8],
        }
    ).to_csv(path, index=False)

    slice_df, nearest_df = _build_slice(path, "2025-05-13")

    assert nearest_df.iloc[0].to_dict() == {"trade_date": "2025-05-13", "rows": 3}
    assert slice_df["stock_code"].tolist() == ["300001.SZ", "300003.SZ", "300002.SZ"]


def test_build_slice_returns_nearest_populated_dates_when_target_missing(tmp_path):
    path = tmp_path / "merged_signals.csv"
    pd.DataFrame(
        {
            "trade_date": ["2025-05-13", "2025-05-19", "2025-05-09"],
            "stock_code": ["300001.SZ", "300002.SZ", "300003.SZ"],
            "score": [1.0, 0.9, 0.8],
        }
    ).to_csv(path, index=False)

    slice_df, nearest_df = _build_slice(path, "2025-05-16")

    assert slice_df.empty
    assert nearest_df["trade_date"].tolist()[:3] == ["2025-05-13", "2025-05-19", "2025-05-09"]
    assert nearest_df["rows"].tolist()[:3] == [1, 1, 1]
