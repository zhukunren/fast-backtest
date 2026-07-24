from __future__ import annotations

import pandas as pd
import pytest

from core.strategy_protocol import (
    MarketFeatureStrategyLike,
    PanelFeatureStrategyLike,
    PanelSignalStrategyLike,
    StrategyLike,
)
from strategies.factory import create_strategy_class


pytestmark = pytest.mark.unit


class _TradeOnlyStrategy:
    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        return df


def _identity_frame(df: pd.DataFrame) -> pd.DataFrame:
    return df


def test_strategy_like_keeps_optional_hooks_optional() -> None:
    strategy = _TradeOnlyStrategy()

    assert isinstance(strategy, StrategyLike)
    assert not isinstance(strategy, MarketFeatureStrategyLike)
    assert not isinstance(strategy, PanelFeatureStrategyLike)
    assert not isinstance(strategy, PanelSignalStrategyLike)


def test_factory_strategy_exposes_cross_sectional_protocol_hooks() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta={
            "sort_spec": ["+market_rank"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "use_market_features": True,
            "market_rank_specs": [
                {
                    "feature_col": "score",
                    "rank_col": "market_rank",
                    "pct_col": "market_pct_rank",
                    "count_col": "market_rank_count",
                    "ascending": False,
                },
            ],
        },
        build_market_features=_identity_frame,
        build_panel_features=_identity_frame,
        build_panel_signals=_identity_frame,
    )
    strategy = strategy_cls()

    assert isinstance(strategy, StrategyLike)
    assert isinstance(strategy, MarketFeatureStrategyLike)
    assert isinstance(strategy, PanelFeatureStrategyLike)
    assert isinstance(strategy, PanelSignalStrategyLike)


def test_factory_strategy_exposes_semantics_without_runtime_effect() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta={
            "sort_spec": ["-score"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        },
        strategy_semantics={
            "strategy_type": "trend_following",
            "holding_period": "medium",
            "market": "A_share",
            "timeframe": "daily",
        },
        strategy_description={
            "entry": "Buy when trend improves.",
            "exit": "Sell when trend weakens.",
            "ranking": "Rank by score.",
        },
        strategy_limits={
            "max_indicators": 30,
            "max_conditions": 10,
            "max_rolling_window": 250,
        },
    )
    strategy = strategy_cls()

    assert strategy.STRATEGY_SEMANTICS["strategy_type"] == "trend_following"
    assert strategy.STRATEGY_DESCRIPTION["ranking"] == "Rank by score."
    assert strategy.STRATEGY_LIMITS["max_rolling_window"] == 250
    assert strategy.trade_function(pd.DataFrame({"score": [1.0]})).equals(pd.DataFrame({"score": [1.0]}))
