from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.results import PortfolioArtifacts, PortfolioRunResult


pytestmark = pytest.mark.unit


def test_portfolio_artifacts_net_value_df_or_none_requires_sum_net_value() -> None:
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "net_value": [1.0],
            }
        )
    )

    assert artifacts.net_value_df_or_none() is None


def test_portfolio_run_result_net_value_df_or_none_returns_none_when_column_missing() -> None:
    result = PortfolioRunResult(
        mode="curve",
        data=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "net_value": [1.0],
            }
        ),
    )

    assert result.net_value_df_or_none() is None


def test_portfolio_run_result_require_net_value_df_raises_when_column_missing() -> None:
    result = PortfolioRunResult(
        mode="curve",
        data=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "net_value": [1.0],
            }
        ),
    )

    with pytest.raises(ValueError, match="回测结果缺少sum_net_value列"):
        result.require_net_value_df()


def test_portfolio_run_result_has_curve_summary_metrics_requires_curve_data_and_metrics() -> None:
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "sum_net_value": [1.0, 1.1],
        }
    )
    result = PortfolioRunResult(
        mode="curve",
        data=merged_df,
        final_net_value=1.1,
        max_drawdown=0.05,
    )

    assert result.has_curve_summary_metrics() is True
