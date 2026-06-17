from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from core.exceptions import ConfigurationError
from core.strategy_spec import get_strategy_spec
from strategies.factory import create_strategy_class
from strategies.strategy_loader import validate_strategy


pytestmark = pytest.mark.unit


def _identity_frame(df: pd.DataFrame) -> pd.DataFrame:
    return df


def _base_meta(**overrides):
    meta = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }
    meta.update(overrides)
    return meta


def test_strategy_spec_rejects_removed_use_market_rank_key() -> None:
    strategy = SimpleNamespace(STRATEGY_META=_base_meta(use_market_rank=True))

    with pytest.raises(ConfigurationError, match="use_market_rank 已移除"):
        get_strategy_spec(module=strategy)


def test_strategy_loader_rejects_removed_use_market_rank_key() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(use_market_rank=True),
    )

    with pytest.raises(ValueError, match="use_market_rank 已移除"):
        validate_strategy(strategy_cls())


@pytest.mark.parametrize(
    ("old_key", "new_key"),
    (
        ("market_rank_feature_col", "market_feature_source_col"),
        ("market_rank_passthrough_cols", "market_feature_passthrough_cols"),
        ("market_rank_col", "market_feature_source_col"),
    ),
)
def test_strategy_spec_rejects_removed_market_feature_field_names(old_key: str, new_key: str) -> None:
    strategy = SimpleNamespace(STRATEGY_META=_base_meta(**{old_key: "score"}))

    with pytest.raises(ConfigurationError, match=f"{old_key} 已移除；请改用 {new_key}"):
        get_strategy_spec(module=strategy)


@pytest.mark.parametrize(
    ("old_key", "new_key"),
    (
        ("market_rank_feature_col", "market_feature_source_col"),
        ("market_rank_passthrough_cols", "market_feature_passthrough_cols"),
        ("market_rank_col", "market_feature_source_col"),
    ),
)
def test_strategy_loader_rejects_removed_market_feature_field_names(old_key: str, new_key: str) -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(**{old_key: "score"}),
    )

    with pytest.raises(ValueError, match=f"{old_key} 已移除；请改用 {new_key}"):
        validate_strategy(strategy_cls())


def test_use_market_features_is_the_only_market_feature_layer_switch() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(use_market_features=True),
        build_market_features=_identity_frame,
    )
    strategy = strategy_cls()

    validate_strategy(strategy)
    spec = get_strategy_spec(module=strategy)

    assert spec.use_market_features is True


def test_strategy_loader_requires_strategy_semantics_to_be_dict() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(),
    )
    strategy = strategy_cls()
    strategy.STRATEGY_SEMANTICS = "trend_following"  # type: ignore[assignment]

    with pytest.raises(ValueError, match="STRATEGY_SEMANTICS 必须为 dict"):
        validate_strategy(strategy)


@pytest.mark.parametrize(
    ("attr_name", "message"),
    (
        ("STRATEGY_DESCRIPTION", "STRATEGY_DESCRIPTION 必须为 dict"),
        ("STRATEGY_LIMITS", "STRATEGY_LIMITS 必须为 dict"),
    ),
)
def test_strategy_loader_requires_static_strategy_dicts(attr_name: str, message: str) -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(),
    )
    strategy = strategy_cls()
    setattr(strategy, attr_name, "invalid")

    with pytest.raises(ValueError, match=message):
        validate_strategy(strategy)


def test_market_feature_source_and_passthrough_fields_are_parsed() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(
            use_market_features=True,
            market_feature_source_col="alpha_score",
            market_feature_passthrough_cols=["industry_strength", "sentiment_score"],
        ),
        build_market_features=_identity_frame,
    )
    strategy = strategy_cls()

    validate_strategy(strategy)
    spec = get_strategy_spec(module=strategy)

    assert spec.market_feature_source_col == "alpha_score"
    assert spec.market_feature_passthrough_cols == ("industry_strength", "sentiment_score")
