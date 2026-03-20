from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from factorlab.evaluator import evaluate_factor_panel


def test_evaluate_factor_panel_respects_lower_better_direction() -> None:
    trade_days = pd.bdate_range("2024-01-02", periods=8)
    stock_codes = ["300001.SZ", "300002.SZ", "300003.SZ", "300004.SZ", "300005.SZ"]
    rows: list[dict[str, object]] = []
    for trade_date in trade_days:
        for rank, stock_code in enumerate(stock_codes, start=1):
            rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": stock_code,
                    "factor_score": -float(rank),
                    "fwd_return_1d": float(rank) * 0.01,
                }
            )
    panel_df = pd.DataFrame(rows)

    summary, tables = evaluate_factor_panel(
        panel_df,
        factor_col="factor_score",
        horizons=(1,),
        quantiles=5,
        min_cross_section_size=3,
        direction="lower_better",
    )

    assert summary["coverage_ratio"] == 1.0
    assert summary["horizons"]["1"]["rankic_mean"] > 0.99
    assert summary["horizons"]["1"]["positive_ratio"] == 1.0
    assert summary["horizons"]["1"]["quantile_spread_mean"] > 0.0
    assert not tables["daily_rankic"].empty
    assert not tables["quantile_returns"].empty
