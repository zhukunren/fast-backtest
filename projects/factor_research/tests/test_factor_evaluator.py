from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from projects.factor_research.factorlab.evaluator import (
    _evaluate_daily_rankic,
    _evaluate_quantile_profile,
    evaluate_factor_panel,
)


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


def test_evaluate_factor_panel_matches_legacy_daily_group_calculation() -> None:
    trade_days = pd.bdate_range("2024-01-02", periods=6)
    stock_codes = ["300001.SZ", "300002.SZ", "300003.SZ", "300004.SZ", "300005.SZ", "300006.SZ"]
    rows: list[dict[str, object]] = []
    for day_idx, trade_date in enumerate(trade_days):
        for stock_idx, stock_code in enumerate(stock_codes):
            rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": stock_code,
                    "factor_score": float((stock_idx * 3 + day_idx) % 7),
                    "fwd_return_1d": float(((stock_idx + 2 * day_idx) % 11) - 5) / 100.0,
                }
            )
    panel_df = pd.DataFrame(rows)

    summary, tables = evaluate_factor_panel(
        panel_df,
        factor_col="factor_score",
        horizons=(1,),
        quantiles=3,
        min_cross_section_size=3,
        direction="higher_better",
    )

    expected_rankic: list[float] = []
    expected_spread: list[float] = []
    expected_monotonicity: list[float] = []
    for _trade_date, group in panel_df.sort_values(["trade_date", "stock_code"]).groupby("trade_date", sort=False):
        rankic, _valid_count = _evaluate_daily_rankic(
            group,
            factor_col="factor_score",
            ret_col="fwd_return_1d",
            min_cross_section_size=3,
            direction="higher_better",
        )
        assert rankic is not None
        expected_rankic.append(rankic)
        _rows, spread, monotonicity = _evaluate_quantile_profile(
            group,
            factor_col="factor_score",
            ret_col="fwd_return_1d",
            quantiles=3,
            direction="higher_better",
            min_cross_section_size=3,
        )
        assert spread is not None
        assert monotonicity is not None
        expected_spread.append(spread)
        expected_monotonicity.append(monotonicity)

    actual = summary["horizons"]["1"]
    assert actual["rankic_mean"] == pytest.approx(float(pd.Series(expected_rankic).mean()))
    assert actual["rankic_std"] == pytest.approx(float(pd.Series(expected_rankic).std(ddof=0)))
    assert actual["quantile_spread_mean"] == pytest.approx(float(pd.Series(expected_spread).mean()))
    assert actual["monotonicity_mean"] == pytest.approx(float(pd.Series(expected_monotonicity).mean()))
    assert len(tables["daily_rankic"]) == len(trade_days)
