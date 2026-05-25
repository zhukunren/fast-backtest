from __future__ import annotations

import pandas as pd
import pytest

from backtest.engine_one_stock_signals import _build_signal_payload
from core.strategy_spec import StrategySpec


pytestmark = pytest.mark.unit


def test_build_signal_payload_preserves_strategy_extra_columns() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["300001.SZ", "300001.SZ"],
            "direction": ["buy", ""],
            "buy_signal": [True, False],
            "sell_signal": [False, False],
            "score": [2.0, 1.0],
            "cluster_id": ["drop_mid|vol_norm", "drop_mild|vol_spike"],
            "alpha_tag": ["x1", "x2"],
        }
    )
    spec = StrategySpec(
        top_n=1,
        sort_spec=(("score", False),),
        price_columns=(),
        use_index_timing=False,
        use_board_timing=False,
        board_index_codes=(),
        require_board_member=False,
        portfolio_num_j=1,
        portfolio_num_i=1,
    )

    _signal_df, payload = _build_signal_payload(df, spec)

    assert "cluster_id" in payload.columns
    assert "alpha_tag" in payload.columns
    assert payload["cluster_id"].tolist() == ["drop_mid|vol_norm"]


def test_build_signal_payload_attaches_industry_from_stock_basic_map() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["300001.SZ", "300001.SZ"],
            "direction": ["buy", ""],
            "buy_signal": [True, False],
            "sell_signal": [False, False],
            "score": [2.0, 1.0],
        }
    )
    spec = StrategySpec(
        top_n=1,
        sort_spec=(("score", False),),
        price_columns=(),
        use_index_timing=False,
        use_board_timing=False,
        board_index_codes=(),
        require_board_member=False,
        portfolio_num_j=1,
        portfolio_num_i=1,
    )

    _signal_df, payload = _build_signal_payload(
        df,
        spec,
        stock_industry_map={"300001.SZ": "电子"},
    )

    assert "industry" in payload.columns
    assert payload["industry"].tolist() == ["电子"]


def test_strategy_spec_serializes_price_columns() -> None:
    spec = StrategySpec(
        top_n=1,
        sort_spec=(("score", False),),
        price_columns=("trade_date", "open", "close", "volume"),
        use_index_timing=False,
        use_board_timing=False,
        board_index_codes=(),
        require_board_member=False,
        portfolio_num_j=1,
        portfolio_num_i=1,
    )

    assert spec.to_dict()["price_columns"] == ["trade_date", "open", "close", "volume"]
