from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.exceptions import ConfigurationError
from strategies.base import BaseStrategy
from strategies.spec import get_strategy_spec


pytestmark = pytest.mark.unit


def _base_meta(**overrides):
    meta = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "use_market_features": False,
    }
    meta.update(overrides)
    return meta


@pytest.mark.parametrize(
    "removed_key",
    [
        "use_market_rank",
        "market_feature_source_col",
        "market_rank_feature_col",
        "market_rank_passthrough_cols",
        "market_rank_col",
        "market_rank_ascending",
        "market_rank_output_col",
        "market_rank_pct_col",
        "market_rank_count_col",
    ],
)
def test_strategy_spec_rejects_removed_market_metadata(removed_key: str) -> None:
    module = SimpleNamespace(STRATEGY_META=_base_meta(**{removed_key: True}))

    with pytest.raises(ConfigurationError, match="已移除"):
        get_strategy_spec(module=module)


def test_explicit_class_builds_panel_only_strategy_contract() -> None:
    class Strategy(BaseStrategy):
        STRATEGY_META = _base_meta()

        def compute_features(self, panel: PanelView) -> FeatureBatch:
            return FeatureBatch(columns={})

        def compute_signals(self, panel: PanelView) -> SignalBatch:
            return SignalBatch(
                buy_raw=np.zeros(panel.row_count, dtype=bool),
                sell_raw=np.zeros(panel.row_count, dtype=bool),
                columns={"score": np.zeros(panel.row_count, dtype=float)},
            )

    strategy = Strategy()

    assert callable(strategy.compute_features)
    assert callable(strategy.compute_signals)
    assert not hasattr(strategy, "trade_function")
    assert not hasattr(strategy, "build_market_features")


def test_market_rank_and_aggregate_specs_are_parsed() -> None:
    module = SimpleNamespace(
        STRATEGY_META=_base_meta(
            use_market_features=True,
            market_rank_specs=[
                {
                    "feature_col": "mf_alpha",
                    "rank_col": "alpha_rank",
                    "pct_col": "alpha_pct_rank",
                    "count_col": "alpha_rank_count",
                    "ascending": False,
                }
            ],
            market_aggregate_specs=[
                {
                    "source_col": "mf_is_up",
                    "output_col": "market_pos_ratio",
                    "agg": "mean",
                }
            ],
            market_feature_passthrough_cols=["mf_quality"],
        )
    )

    spec = get_strategy_spec(module=module)

    assert spec.use_market_features is True
    assert spec.market_rank_specs[0].feature_col == "mf_alpha"
    assert spec.market_rank_specs[0].rank_col == "alpha_rank"
    assert spec.market_aggregate_specs[0].output_col == "market_pos_ratio"
    assert spec.market_feature_passthrough_cols == ("mf_quality",)


def test_market_features_accept_aggregate_only_contract() -> None:
    module = SimpleNamespace(
        STRATEGY_META=_base_meta(
            use_market_features=True,
            market_rank_specs=[],
            market_aggregate_specs=[
                {
                    "source_col": "mf_is_up",
                    "output_col": "market_pos_ratio",
                    "agg": "mean",
                }
            ],
        )
    )

    spec = get_strategy_spec(module=module)

    assert spec.market_rank_specs == ()
    assert len(spec.market_aggregate_specs) == 1
