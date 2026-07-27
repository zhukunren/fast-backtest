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


def _rank_specs():
    return [
        {
            "feature_col": "alpha_score",
            "rank_col": "alpha_rank",
            "pct_col": "alpha_pct_rank",
            "count_col": "alpha_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "risk_score",
            "rank_col": "risk_rank",
            "pct_col": "risk_pct_rank",
            "count_col": "risk_rank_count",
            "ascending": True,
        },
    ]


def _aggregate_specs():
    return [
        {
            "source_col": "mf_is_up",
            "output_col": "market_pos_ratio",
            "agg": "mean",
        },
        {
            "source_col": "mf_ret5",
            "output_col": "market_median_ret5",
            "agg": "median",
        },
    ]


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
        ("market_feature_source_col", "market_rank_specs"),
        ("market_rank_feature_col", "market_rank_specs"),
        ("market_rank_passthrough_cols", "market_feature_passthrough_cols"),
        ("market_rank_col", "market_rank_specs"),
        ("market_rank_ascending", "market_rank_specs"),
        ("market_rank_output_col", "market_rank_specs"),
        ("market_rank_pct_col", "market_rank_specs"),
        ("market_rank_count_col", "market_rank_specs"),
    ),
)
def test_strategy_spec_rejects_removed_market_feature_field_names(old_key: str, new_key: str) -> None:
    strategy = SimpleNamespace(STRATEGY_META=_base_meta(**{old_key: "score"}))

    with pytest.raises(ConfigurationError, match=f"{old_key} 已移除；请改用 {new_key}"):
        get_strategy_spec(module=strategy)


@pytest.mark.parametrize(
    ("old_key", "new_key"),
    (
        ("market_feature_source_col", "market_rank_specs"),
        ("market_rank_feature_col", "market_rank_specs"),
        ("market_rank_passthrough_cols", "market_feature_passthrough_cols"),
        ("market_rank_col", "market_rank_specs"),
        ("market_rank_ascending", "market_rank_specs"),
        ("market_rank_output_col", "market_rank_specs"),
        ("market_rank_pct_col", "market_rank_specs"),
        ("market_rank_count_col", "market_rank_specs"),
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
        strategy_meta=_base_meta(use_market_features=True, market_rank_specs=_rank_specs()),
        build_market_features=_identity_frame,
    )
    strategy = strategy_cls()

    validate_strategy(strategy)
    spec = get_strategy_spec(module=strategy)

    assert spec.use_market_features is True
    assert [item.feature_col for item in spec.market_rank_specs] == ["alpha_score", "risk_score"]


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


def test_market_rank_specs_and_passthrough_fields_are_parsed() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(
            use_market_features=True,
            market_rank_specs=_rank_specs(),
            market_feature_passthrough_cols=["industry_strength", "sentiment_score"],
        ),
        build_market_features=_identity_frame,
    )
    strategy = strategy_cls()

    validate_strategy(strategy)
    spec = get_strategy_spec(module=strategy)

    assert [item.to_dict() for item in spec.market_rank_specs] == _rank_specs()
    assert spec.market_feature_passthrough_cols == ("industry_strength", "sentiment_score")


def test_market_aggregate_specs_are_parsed() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(
            use_market_features=True,
            market_rank_specs=_rank_specs(),
            market_aggregate_specs=_aggregate_specs(),
            market_feature_passthrough_cols=["industry_strength"],
        ),
        build_market_features=_identity_frame,
    )
    strategy = strategy_cls()

    validate_strategy(strategy)
    spec = get_strategy_spec(module=strategy)

    assert [item.to_dict() for item in spec.market_rank_specs] == _rank_specs()
    assert [item.to_dict() for item in spec.market_aggregate_specs] == _aggregate_specs()
    assert spec.market_feature_passthrough_cols == ("industry_strength",)


@pytest.mark.parametrize(
    ("field", "reserved_column"),
    (
        ("rank_feature", "CLOSE"),
        ("rank_rank", "trade_date"),
        ("rank_pct", "buy_signal_raw"),
        ("rank_count", "__market_rank_row_order__"),
        ("aggregate_source", "volume"),
        ("aggregate_output", "direction"),
        ("passthrough", "stock_code"),
        ("passthrough", "next_up_limit_ok"),
        ("passthrough", "__risk_portfolio_position_ratio_input__"),
    ),
)
def test_market_feature_declarations_reject_framework_reserved_columns(
    field: str,
    reserved_column: str,
) -> None:
    rank_specs = [dict(_rank_specs()[0])]
    aggregate_specs: list[dict[str, object]] = []
    passthrough_cols: list[str] = []
    if field.startswith("rank_"):
        rank_field = {
            "rank_feature": "feature_col",
            "rank_rank": "rank_col",
            "rank_pct": "pct_col",
            "rank_count": "count_col",
        }[field]
        rank_specs[0][rank_field] = reserved_column
    elif field.startswith("aggregate_"):
        aggregate_specs = [dict(_aggregate_specs()[0])]
        aggregate_field = {
            "aggregate_source": "source_col",
            "aggregate_output": "output_col",
        }[field]
        aggregate_specs[0][aggregate_field] = reserved_column
    else:
        passthrough_cols = [reserved_column]

    strategy = SimpleNamespace(
        STRATEGY_META=_base_meta(
            use_market_features=True,
            market_rank_specs=rank_specs,
            market_aggregate_specs=aggregate_specs,
            market_feature_passthrough_cols=passthrough_cols,
        )
    )

    with pytest.raises(ConfigurationError, match="框架保留列"):
        get_strategy_spec(module=strategy)


def test_strategy_loader_rejects_market_price_column_before_feature_attachment() -> None:
    rank_specs = [dict(_rank_specs()[0])]
    rank_specs[0]["feature_col"] = "close"
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(
            use_market_features=True,
            market_rank_specs=rank_specs,
        ),
        build_market_features=_identity_frame,
    )

    with pytest.raises(ValueError, match="框架保留列"):
        validate_strategy(strategy_cls())


def test_use_market_features_accepts_aggregate_specs_without_rank_specs() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(
            use_market_features=True,
            market_aggregate_specs=_aggregate_specs(),
        ),
        build_market_features=_identity_frame,
    )
    strategy = strategy_cls()

    validate_strategy(strategy)
    spec = get_strategy_spec(module=strategy)

    assert spec.market_rank_specs == ()
    assert [item.to_dict() for item in spec.market_aggregate_specs] == _aggregate_specs()


def test_use_market_features_requires_market_rank_specs() -> None:
    strategy_cls = create_strategy_class(
        trade_function=_identity_frame,
        strategy_meta=_base_meta(use_market_features=True),
        build_market_features=_identity_frame,
    )

    with pytest.raises(ValueError, match="market_rank_specs 或 market_aggregate_specs"):
        validate_strategy(strategy_cls())
