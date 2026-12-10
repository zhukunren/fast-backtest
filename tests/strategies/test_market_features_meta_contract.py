from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.exceptions import ConfigurationError
from strategies.base import BaseStrategy
from strategies.spec import get_advanced_strategy_spec, get_strategy_spec

pytestmark = pytest.mark.unit


def _base_meta(**overrides):
    meta = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }
    meta.update(overrides)
    return meta


@pytest.mark.parametrize(
    "removed_key",
    [
        "market_rank_specs",
        "market_aggregate_specs",
        "use_market_features",
        "market_feature_passthrough_cols",
        "cross_section_transform_specs",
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


def test_one_cross_section_contract_parses_ranks_and_aggregates() -> None:
    module = SimpleNamespace(
        STRATEGY_META=_base_meta(
            cross_section_specs=[
                {
                    "source_col": "mf_alpha",
                    "output_col": "alpha_rank",
                    "pct_col": "alpha_pct_rank",
                    "count_col": "alpha_count",
                    "method": "rank",
                },
                {"source_col": "mf_is_up", "output_col": "market_pos_ratio", "method": "mean"},
            ]
        )
    )
    basic = get_strategy_spec(module=module)
    specs = get_advanced_strategy_spec(module=module).cross_section_specs
    assert not hasattr(basic, "market_rank_specs")
    assert specs[0].output_names == ("alpha_rank", "alpha_pct_rank", "alpha_count")
    assert specs[0].rank_method == "average"
    assert specs[1].method == "mean"


def test_cross_section_accepts_aggregate_only_contract() -> None:
    module = SimpleNamespace(
        STRATEGY_META=_base_meta(
            cross_section_specs=[{"source_col": "mf_is_up", "output_col": "ratio", "method": "mean"}]
        )
    )
    specs = get_advanced_strategy_spec(module=module).cross_section_specs
    assert len(specs) == 1 and specs[0].method == "mean"


@pytest.mark.parametrize(
    "changes",
    [
        {"output_col": "close"},
        {"output_col": "a"},
        {"pct_col": "rank"},
        {"rank_method": "unknown"},
        {"sample": {"missing": "zero"}},
        {"unknown": True},
    ],
)
def test_unified_cross_section_rejects_invalid_contracts(changes) -> None:
    from strategies.api import CrossSectionSpec

    with pytest.raises(ValueError):
        CrossSectionSpec.from_value({"source_col": "a", "output_col": "rank", "method": "rank", **changes})
