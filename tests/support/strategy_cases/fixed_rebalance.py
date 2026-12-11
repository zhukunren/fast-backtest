"""Minimal fixed-rebalance descriptor fixture."""

from strategies.api import BaseStrategy, validate_target_weights

TARGET_WEIGHTS = {
    "510170.SH": 0.075,
    "510300.SH": 0.075,
    "510500.SH": 0.075,
    "511010.SH": 0.15,
    "511260.SH": 0.4,
    "513100.SH": 0.075,
    "513500.SH": 0.075,
    "518880.SH": 0.075,
}


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "fixed_rebalance",
        "sort_spec": ["-fixed_rebalance"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "target_weights": TARGET_WEIGHTS,
    }
    TARGET_WEIGHT_PLAN = validate_target_weights(
        TARGET_WEIGHTS,
        construction={"mode": "fixed_weight", "rebalance_frequency": "month_start", "normalize_weights": False},
    )
