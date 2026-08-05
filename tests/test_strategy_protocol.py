from __future__ import annotations

import pandas as pd
import pytest

from strategies.api import create_strategy_class
from strategies.protocol import (
    PanelFeatureStrategyLike,
    PanelSignalStrategyLike,
    SingleSignalStrategyLike,
    StrategyLike,
)


pytestmark = pytest.mark.unit


class _MetaOnlyStrategy:
    STRATEGY_META = {}


def _identity_frame(df: pd.DataFrame) -> pd.DataFrame:
    return df


def _meta() -> dict[str, object]:
    return {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }


def test_strategy_like_keeps_execution_hooks_optional() -> None:
    strategy = _MetaOnlyStrategy()

    assert isinstance(strategy, StrategyLike)
    assert not isinstance(strategy, PanelFeatureStrategyLike)
    assert not isinstance(strategy, PanelSignalStrategyLike)
    assert not isinstance(strategy, SingleSignalStrategyLike)


def test_factory_strategy_exposes_panel_protocol_hooks() -> None:
    strategy_cls = create_strategy_class(
        strategy_meta=_meta(),
        build_panel_features=_identity_frame,
        build_panel_signals=_identity_frame,
    )
    strategy = strategy_cls()

    assert isinstance(strategy, StrategyLike)
    assert isinstance(strategy, PanelFeatureStrategyLike)
    assert isinstance(strategy, PanelSignalStrategyLike)
    assert not isinstance(strategy, SingleSignalStrategyLike)


def test_factory_strategy_exposes_single_protocol_hook() -> None:
    strategy_cls = create_strategy_class(
        strategy_meta=_meta(),
        build_single_signals=_identity_frame,
    )
    strategy = strategy_cls()

    assert isinstance(strategy, SingleSignalStrategyLike)
    assert not isinstance(strategy, PanelFeatureStrategyLike)
    assert strategy.build_single_signals(pd.DataFrame({"score": [1.0]})).equals(
        pd.DataFrame({"score": [1.0]})
    )


def test_factory_strategy_preserves_authoring_metadata() -> None:
    strategy_cls = create_strategy_class(
        strategy_meta=_meta(),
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
        build_single_signals=_identity_frame,
    )
    strategy = strategy_cls()

    assert strategy.STRATEGY_SEMANTICS["strategy_type"] == "trend_following"
    assert strategy.STRATEGY_DESCRIPTION["ranking"] == "Rank by score."
    assert strategy.STRATEGY_LIMITS["max_rolling_window"] == 250
