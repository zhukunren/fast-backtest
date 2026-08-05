from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from core.exceptions import ConfigurationError
from strategies.api import create_strategy_class
from strategies.spec import get_strategy_spec


pytestmark = pytest.mark.unit


def _base_meta(**overrides):
    meta = {
        "execution_mode": "panel",
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "use_market_features": False,
    }
    meta.update(overrides)
    return meta


def _identity(panel: pd.DataFrame) -> pd.DataFrame:
    return panel.copy()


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


def test_factory_builds_panel_only_strategy_class() -> None:
    strategy_class = create_strategy_class(
        strategy_meta=_base_meta(),
        build_panel_features=_identity,
        build_panel_signals=_identity,
    )
    strategy = strategy_class()

    assert callable(strategy.build_panel_features)
    assert callable(strategy.build_panel_signals)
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
