from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from core.research_identity import stable_hash
from strategies.advanced import PortfolioConstructionSpec
from strategies.portfolio import TargetWeightContext
from strategies.portfolio_allocation import allocate_target_weights
from strategies.target_weights import ResolvedPortfolioPolicy, validate_absolute_weights

pytestmark = pytest.mark.unit
POLICY = ResolvedPortfolioPolicy(1.0, 0.0, 1.0)
CODES = frozenset({"AAA.SZ", "BBB.SZ", "CCC.SZ"})


def _validate(weights, *, policy=POLICY, actual=None):
    return validate_absolute_weights(weights, policy=policy, actual_weights=actual or {}, known_codes=CODES)


def test_absolute_weights_keep_cash_and_allow_empty_liquidation():
    assert dict(_validate({"AAA.SZ": 0.18, "BBB.SZ": 0.12})) == {"AAA.SZ": 0.18, "BBB.SZ": 0.12}
    assert dict(_validate({})) == {}
    assert dict(_validate({"AAA.SZ": 0})) == {}
    with pytest.raises(ValueError, match="None"):
        _validate(None)


@pytest.mark.parametrize("value", [True, np.bool_(False), "0.3", -0.1, np.nan, np.inf, None])
def test_absolute_weights_reject_invalid_numbers(value):
    with pytest.raises(ValueError):
        _validate({"AAA.SZ": value})


@pytest.mark.parametrize("weights", [{"aaa.sz": 0.1, " AAA.SZ ": 0.2}, {1: 0.2}, {" ": 0}, {"UNKNOWN": 0}])
def test_absolute_weights_reject_invalid_symbols(weights):
    with pytest.raises(ValueError):
        _validate(weights)


def test_limits_include_cash_and_first_entry_turnover():
    with pytest.raises(ValueError, match="total exposure"):
        _validate({"AAA.SZ": 0.6}, policy=ResolvedPortfolioPolicy(0.5, 0.5, 1.0))
    with pytest.raises(ValueError, match="max_single_weight"):
        _validate({"AAA.SZ": 0.3}, policy=replace(POLICY, max_single_weight=0.2))
    with pytest.raises(ValueError, match="max_positions"):
        _validate({"AAA.SZ": 0.1, "BBB.SZ": 0.1}, policy=replace(POLICY, max_positions=1))
    limited = replace(POLICY, max_turnover=0.2)
    with pytest.raises(ValueError, match="max_turnover"):
        _validate({"AAA.SZ": 0.3}, policy=limited)
    assert _validate({"AAA.SZ": 0.2}, policy=limited)["AAA.SZ"] == 0.2
    with pytest.raises(ValueError, match="max_turnover"):
        _validate({}, policy=limited, actual={"AAA.SZ": 0.21})
    assert _validate({"AAA.SZ": 0.6}, policy=POLICY, actual={"AAA.SZ": 0.9})["AAA.SZ"] == 0.6


def test_resolved_policy_intersects_limits_once_and_does_not_use_slots():
    construction = PortfolioConstructionSpec.from_value(
        {
            "mode": "target_weight",
            "cash_buffer": 0.1,
            "target_exposure": 0.8,
            "max_single_weight": 0.2,
            "max_positions": 4,
        }
    )
    account = SimpleNamespace(
        cash_buffer_pct=0.2,
        max_gross_exposure=0.9,
        max_single_position_pct=0.3,
        max_positions=0,
        portfolio_num_i=1,
        portfolio_num_j=1,
    )
    resolved = ResolvedPortfolioPolicy.resolve(account, construction)
    assert resolved.to_dict() == {
        "max_gross_exposure": 0.8,
        "cash_buffer": 0.2,
        "max_single_weight": 0.2,
        "max_positions": 4,
        "max_turnover": None,
    }
    account.max_positions = False
    with pytest.raises(ValueError, match="max_positions"):
        ResolvedPortfolioPolicy.resolve(account, construction)


@pytest.mark.parametrize(
    "overrides",
    [
        {"cash_buffer": False},
        {"target_exposure": "0.5"},
        {"max_positions": False},
        {"normalize_weights": True},
        {"eligibility_col": None},
        {"score_col": " "},
        {"rebalance_frequency": "weekly"},
        {"retry_policy": "never"},
        {"decision_timing": "open"},
        {"execution_timing": "close"},
        {"rebalance_frequency": "custom", "rebalance_dates": ["2025-02-30"]},
        {"rebalance_frequency": "custom", "rebalance_dates": ["2025-01-01", "2025-01-01"]},
        {"rebalance_frequency": "custom", "rebalance_dates": "2025-01-01,2025-01-01"},
        {"rebalance_frequency": "custom", "rebalance_dates": " "},
        {"rebalance_dates": ["2025-01-01"]},
        {"unexpected": 1},
    ],
)
def test_dynamic_construction_rejects_conflicting_or_invalid_configuration(overrides):
    with pytest.raises(ValueError):
        PortfolioConstructionSpec.from_value({"mode": "target_weight", **overrides})


def test_dynamic_construction_round_trip_and_full_cash_policy():
    spec = PortfolioConstructionSpec.from_value(
        {
            "mode": "target_weight",
            "cash_buffer": 1.0,
            "rebalance_frequency": "custom",
            "rebalance_dates": ["2025-01-03", "2025-01-02"],
        }
    )
    assert spec.rebalance_dates == ("2025-01-02", "2025-01-03")
    assert PortfolioConstructionSpec.from_value(spec.to_dict()) == spec
    assert ResolvedPortfolioPolicy.resolve(SimpleNamespace(), spec).max_gross_exposure == 0


@pytest.mark.parametrize("from_mapping", [False, True])
def test_dynamic_numpy_scalars_have_native_json_and_identity(from_mapping):
    values = {
        "mode": "target_weight",
        "normalize_weights": False,
        "cash_buffer": np.float32(0.125),
        "target_exposure": np.float64(0.75),
        "max_single_weight": np.float32(0.25),
        "max_turnover": np.float32(0.5),
        "max_positions": np.int64(3),
    }
    construction = PortfolioConstructionSpec.from_value(values) if from_mapping else PortfolioConstructionSpec(**values)
    native = PortfolioConstructionSpec.from_value(
        {
            "mode": "target_weight",
            "cash_buffer": 0.125,
            "target_exposure": 0.75,
            "max_single_weight": 0.25,
            "max_turnover": 0.5,
            "max_positions": 3,
        }
    )
    assert type(construction.max_positions) is int
    for name in ("cash_buffer", "target_exposure", "max_single_weight", "max_turnover"):
        assert type(getattr(construction, name)) is float
    assert json.loads(json.dumps(construction.to_dict(), allow_nan=False)) == native.to_dict()
    assert stable_hash(construction.to_dict()) == stable_hash(native.to_dict())


def test_resolved_policy_numpy_scalars_have_native_json_and_identity():
    policy = ResolvedPortfolioPolicy(
        np.float32(0.75), np.float32(0.125), np.float32(0.25), max_positions=np.int64(3), max_turnover=np.float32(0.5)
    )
    native = ResolvedPortfolioPolicy(0.75, 0.125, 0.25, max_positions=3, max_turnover=0.5)
    assert type(policy.max_positions) is int
    for name in ("max_gross_exposure", "cash_buffer", "max_single_weight", "max_turnover"):
        assert type(getattr(policy, name)) is float
    assert json.loads(json.dumps(policy.to_dict(), allow_nan=False)) == native.to_dict()
    assert stable_hash(policy.to_dict()) == stable_hash(native.to_dict())


@pytest.mark.parametrize(
    "method, expected",
    [
        ("equal_weight", {"AAA.SZ": 0.3, "BBB.SZ": 0.3}),
        ("score_weight", {"AAA.SZ": 0.45, "BBB.SZ": 0.15}),
        ("inverse_volatility", {"AAA.SZ": 0.4, "BBB.SZ": 0.2}),
    ],
)
def test_allocation_matches_hand_calculated_weights_independent_of_input_order(method, expected):
    frame = pd.DataFrame(
        {
            "stock_code": ["BBB.SZ", "AAA.SZ", "CCC.SZ"],
            "eligible": [True, True, False],
            "score": [1.0, 3.0, 9.0],
            "volatility": [0.2, 0.1, 0.3],
        }
    )
    for inputs in (frame, frame.iloc[::-1]):
        assert allocate_target_weights(inputs, policy=POLICY, method=method, target_exposure=0.6) == pytest.approx(
            expected
        )


def test_allocation_caps_leave_cash_and_zero_scores_are_cash():
    frame = pd.DataFrame({"stock_code": ["BBB.SZ", "AAA.SZ"], "eligible": [True, True], "score": [1.0, 3.0]})
    assert allocate_target_weights(frame, policy=replace(POLICY, max_single_weight=0.2), method="score_weight") == {
        "AAA.SZ": 0.2,
        "BBB.SZ": 0.2,
    }
    assert allocate_target_weights(frame, policy=replace(POLICY, max_positions=1), target_exposure=0.3) == {
        "AAA.SZ": 0.3
    }
    frame["score"] = 0.0
    assert allocate_target_weights(frame, policy=POLICY, method="score_weight") == {}


def test_allocation_handles_extreme_finite_inputs():
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "eligible": [True, True],
            "score": [1e308, 1e308],
            "volatility": [1e-320, 1e-320],
        }
    )
    for method in ("score_weight", "inverse_volatility"):
        assert allocate_target_weights(frame, policy=POLICY, method=method) == {"AAA.SZ": 0.5, "BBB.SZ": 0.5}


@pytest.mark.parametrize(
    "column, values",
    [
        ("stock_code", [None, "BBB.SZ"]),
        ("stock_code", [1, "BBB.SZ"]),
        ("stock_code", ["bbb.sz", "BBB.SZ"]),
        ("eligible", [1, 0]),
        ("eligible", [True, None]),
        ("score", ["1", "2"]),
        ("score", [np.inf, 1]),
        ("score", [-1, 1]),
    ],
)
def test_allocation_rejects_malformed_inputs(column, values):
    frame = pd.DataFrame({"stock_code": ["AAA.SZ", "BBB.SZ"], "eligible": [True, True], "score": [1.0, 1.0]})
    frame[column] = values
    with pytest.raises(ValueError):
        allocate_target_weights(frame, policy=POLICY, method="score_weight")


def test_context_isolates_market_and_nested_state_and_distinguishes_targets():
    frame = pd.DataFrame({"stock_code": ["AAA.SZ"], "score": [1.0], "extra": [[1, 2]]})
    params = {"levels": [1, 2], "nested": {"value": 3}}
    actual = {"AAA.SZ": 0.25}
    context = TargetWeightContext(
        pd.Timestamp("2025-01-02"), frame, parameters=params, actual_weights=actual, last_target_weights={"AAA.SZ": 0.3}
    )
    actual["AAA.SZ"] = 0.99
    frame.loc[0, "score"] = 9.0
    frame.loc[0, "extra"].append(3)
    params["levels"].append(3)
    copied = context.market_slice
    copied.loc[0, "score"] = 10
    copied.loc[0, "extra"].append(4)
    assert context.market_slice.loc[0, "score"] == 1.0
    assert context.market_slice.loc[0, "extra"] == [1, 2]
    assert context.parameters["levels"] == (1, 2)
    assert context.actual_weights == {"AAA.SZ": 0.25}
    assert context.previous_weights == context.last_target_weights == {"AAA.SZ": 0.3}
    with pytest.raises(TypeError):
        context.parameters["nested"]["value"] = 4
    with pytest.raises(TypeError):
        context.actual_weights["AAA.SZ"] = 0.5


def test_context_rejects_future_rows():
    with pytest.raises(ValueError, match="future rows"):
        TargetWeightContext(pd.Timestamp("2025-01-02"), pd.DataFrame({"trade_date": [pd.Timestamp("2025-01-03")]}))
