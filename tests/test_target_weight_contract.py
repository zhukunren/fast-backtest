from __future__ import annotations

import math

import pytest

from strategies.portfolio import validate_target_weights


pytestmark = pytest.mark.unit


def test_target_weights_normalize_to_investable_exposure_with_cash_buffer() -> None:
    plan = validate_target_weights(
        {"bbb.sz": 1, "AAA.SZ": 3},
        construction={"cash_buffer": 0.2, "normalize_weights": True},
    )

    assert dict(plan.weights) == pytest.approx({"AAA.SZ": 0.6, "BBB.SZ": 0.2})
    assert sum(plan.weights.values()) == pytest.approx(0.8)


def test_target_weights_enforce_single_asset_limit_after_normalization() -> None:
    with pytest.raises(ValueError, match="max_single_weight"):
        validate_target_weights(
            {"AAA.SZ": 3, "BBB.SZ": 1},
            construction={"max_single_weight": 0.6},
        )


def test_target_weights_enforce_turnover_including_cash() -> None:
    accepted = validate_target_weights(
        {"AAA.SZ": 0.5, "BBB.SZ": 0.4},
        construction={"normalize_weights": False, "max_turnover": 0.2},
        previous_weights={"AAA.SZ": 0.6, "BBB.SZ": 0.3},
    )
    assert dict(accepted.weights) == {"AAA.SZ": 0.5, "BBB.SZ": 0.4}

    with pytest.raises(ValueError, match="exceeds max_turnover"):
        validate_target_weights(
            {"AAA.SZ": 0.2, "BBB.SZ": 0.7},
            construction={"normalize_weights": False, "max_turnover": 0.2},
            previous_weights={"AAA.SZ": 0.6, "BBB.SZ": 0.3},
        )


def test_target_weights_reject_case_normalized_duplicate_symbols() -> None:
    with pytest.raises(ValueError, match="duplicate target-weight symbol"):
        validate_target_weights({"aaa.sz": 0.5, "AAA.SZ": 0.5})


@pytest.mark.parametrize("value", ["not-a-number", -0.1, math.nan, math.inf, -math.inf])
def test_target_weights_reject_invalid_negative_or_nonfinite_values(value: object) -> None:
    with pytest.raises((TypeError, ValueError)):
        validate_target_weights({"AAA.SZ": value})


def test_target_weights_reject_boolean_values_for_current_and_previous_weights() -> None:
    with pytest.raises(ValueError, match="numeric, not bool"):
        validate_target_weights({"AAA.SZ": True})
    with pytest.raises(ValueError, match="numeric, not bool"):
        validate_target_weights(
            {"AAA.SZ": 1.0},
            construction={"max_turnover": 1.0},
            previous_weights={"AAA.SZ": False},
        )


def test_target_weights_reject_non_normalized_exposure_above_cash_limit() -> None:
    with pytest.raises(ValueError, match="above investable exposure"):
        validate_target_weights(
            {"AAA.SZ": 0.8},
            construction={"cash_buffer": 0.25, "normalize_weights": False},
        )


def test_target_weight_plan_serializes_construction_contract() -> None:
    plan = validate_target_weights(
        {"AAA.SZ": 0.5},
        construction={"cash_buffer": 0.25, "normalize_weights": False},
    )

    payload = plan.to_dict()
    assert payload["weights"] == {"AAA.SZ": 0.5}
    assert payload["portfolio_construction"]["cash_buffer"] == 0.25
    assert payload["portfolio_construction"]["normalize_weights"] is False


@pytest.mark.parametrize("weights", [{}, None, {" ": 1.0}, {"AAA.SZ": 0.0}])
def test_target_weights_reject_empty_symbols_and_zero_exposure(weights) -> None:
    with pytest.raises((TypeError, ValueError)):
        validate_target_weights(weights)


def test_target_weights_require_valid_previous_weights_for_turnover() -> None:
    construction = {"max_turnover": 1.0}
    with pytest.raises(ValueError, match="previous_weights is required"):
        validate_target_weights({"AAA.SZ": 1.0}, construction=construction)
    with pytest.raises(ValueError, match="must be a mapping"):
        validate_target_weights(
            {"AAA.SZ": 1.0},
            construction=construction,
            previous_weights=[],
        )
    with pytest.raises(ValueError, match="empty or duplicate"):
        validate_target_weights(
            {"AAA.SZ": 1.0},
            construction=construction,
            previous_weights={" ": 0.0},
        )
    with pytest.raises(ValueError, match="empty or duplicate"):
        validate_target_weights(
            {"AAA.SZ": 1.0},
            construction=construction,
            previous_weights={"aaa.sz": 0.5, "AAA.SZ": 0.5},
        )


@pytest.mark.parametrize("value", [-0.1, math.nan, math.inf])
def test_target_weights_reject_invalid_previous_numeric_values(value: float) -> None:
    with pytest.raises(ValueError, match="finite and non-negative"):
        validate_target_weights(
            {"AAA.SZ": 1.0},
            construction={"max_turnover": 1.0},
            previous_weights={"AAA.SZ": value},
        )


def test_target_weights_reject_previous_exposure_above_one() -> None:
    with pytest.raises(ValueError, match="must not exceed total exposure 1"):
        validate_target_weights(
            {"AAA.SZ": 1.0},
            construction={"max_turnover": 1.0},
            previous_weights={"AAA.SZ": 0.8, "BBB.SZ": 0.3},
        )
