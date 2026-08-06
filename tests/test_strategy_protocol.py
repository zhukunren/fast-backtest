from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.base import BaseStrategy
from strategies.protocol import (
    PanelFeatureStrategyLike,
    PanelSignalStrategyLike,
    SingleSignalStrategyLike,
    StrategyLike,
)


pytestmark = pytest.mark.unit


class _MetaOnlyStrategy:
    STRATEGY_META = {}


class _PanelStrategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
    }
    STRATEGY_SEMANTICS = {"strategy_type": "trend_following"}
    STRATEGY_DESCRIPTION = {"ranking": "Rank by score."}
    STRATEGY_LIMITS = {"max_rolling_window": 250}

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return FeatureBatch(columns={"feature": np.arange(panel.row_count, dtype=float)})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return SignalBatch(
            buy_raw=np.zeros(panel.row_count, dtype=bool),
            sell_raw=np.zeros(panel.row_count, dtype=bool),
            columns={"score": np.zeros(panel.row_count, dtype=float)},
        )


class _SingleStrategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "single",
    }

    def build_single_signals(self, frame: pd.DataFrame) -> pd.DataFrame:
        return frame.copy()


def test_strategy_like_keeps_execution_hooks_optional() -> None:
    strategy = _MetaOnlyStrategy()

    assert isinstance(strategy, StrategyLike)
    assert not isinstance(strategy, PanelFeatureStrategyLike)
    assert not isinstance(strategy, PanelSignalStrategyLike)
    assert not isinstance(strategy, SingleSignalStrategyLike)


def test_explicit_panel_strategy_exposes_panel_protocol_hooks() -> None:
    strategy = _PanelStrategy()

    assert isinstance(strategy, StrategyLike)
    assert isinstance(strategy, PanelFeatureStrategyLike)
    assert isinstance(strategy, PanelSignalStrategyLike)
    assert not isinstance(strategy, SingleSignalStrategyLike)


def test_explicit_single_strategy_exposes_only_single_protocol_hook() -> None:
    strategy = _SingleStrategy()

    assert isinstance(strategy, SingleSignalStrategyLike)
    assert not isinstance(strategy, PanelFeatureStrategyLike)
    source = pd.DataFrame({"score": [1.0]})
    assert strategy.build_single_signals(source).equals(source)


def test_strategy_class_preserves_authoring_metadata() -> None:
    strategy = _PanelStrategy()

    assert strategy.STRATEGY_SEMANTICS["strategy_type"] == "trend_following"
    assert strategy.STRATEGY_DESCRIPTION["ranking"] == "Rank by score."
    assert strategy.STRATEGY_LIMITS["max_rolling_window"] == 250
