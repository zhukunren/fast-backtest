from __future__ import annotations

import pandas as pd

from core.strategy_spec import get_strategy_spec
from strategies import load_strategy


def _sample_price_frame(stock_code: str = "000001.SZ", periods: int = 90) -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=periods)
    close = [10.0 + idx * 0.05 for idx in range(periods)]
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": [stock_code] * periods,
            "open": close,
            "high": [value * 1.02 for value in close],
            "low": [value * 0.98 for value in close],
            "close": close,
            "volume": [1_000_000.0] * periods,
        }
    )


def test_cross_sectional_momentum_rank_strategy_contract() -> None:
    strategy = load_strategy("strategy_library.generated.codex_cross_sectional_momentum_rank")
    df = _sample_price_frame()

    feature_df = strategy.build_market_features(df)
    ranked_df = df.merge(feature_df, on=["trade_date", "stock_code"], how="left", sort=False)
    ranked_df["cross_section_rank"] = 1
    ranked_df["cross_section_rank_count"] = 1
    ranked_df["cross_section_pct_rank"] = 1.0

    out = strategy.trade_function(ranked_df)

    assert strategy.STRATEGY_META["use_market_features"] is True
    assert strategy.STRATEGY_SEMANTICS["strategy_type"] == "factor"
    assert strategy.STRATEGY_SEMANTICS["market"] == "A_share"
    assert feature_df.columns.tolist() == [
        "trade_date",
        "stock_code",
        "cross_section_score",
        "mom_20",
        "mom_60",
        "ma_20",
        "ma_60",
        "volume_ratio_20",
    ]
    assert strategy.STRATEGY_META["market_rank_specs"] == [
        {
            "feature_col": "cross_section_score",
            "rank_col": "cross_section_rank",
            "pct_col": "cross_section_pct_rank",
            "count_col": "cross_section_rank_count",
            "ascending": False,
        },
    ]
    assert strategy.STRATEGY_META["market_feature_passthrough_cols"] == [
        "mom_20",
        "mom_60",
        "ma_20",
        "ma_60",
        "volume_ratio_20",
    ]
    assert "cross_section_score" in out.columns
    assert "mom_20" in out.columns
    assert "cross_section_rank" in out.columns
    assert "buy_signal_raw" in out.columns
    assert "sell_signal_raw" in out.columns
    assert "direction" in out.columns


def test_cross_sectional_momentum_rank_strategy_spec_passthrough_contract() -> None:
    strategy = load_strategy("strategy_library.generated.codex_cross_sectional_momentum_rank")
    spec = get_strategy_spec(module=strategy)

    assert spec.use_market_features is True
    assert [item.to_dict() for item in spec.market_rank_specs] == strategy.STRATEGY_META["market_rank_specs"]
    assert spec.market_feature_passthrough_cols == (
        "mom_20",
        "mom_60",
        "ma_20",
        "ma_60",
        "volume_ratio_20",
    )
