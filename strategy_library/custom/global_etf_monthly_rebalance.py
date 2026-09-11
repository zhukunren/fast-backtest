from __future__ import annotations

from strategies.api import BaseStrategy
from strategies.api import TargetWeightPlan
from strategies.api import validate_target_weights


TARGET_WEIGHTS: dict[str, float] = {
    "510300.SH": 0.075,
    "510500.SH": 0.075,
    "513500.SH": 0.075,
    "513100.SH": 0.075,
    "511010.SH": 0.15,
    "511260.SH": 0.40,
    "518880.SH": 0.075,
    "510170.SH": 0.075,
}

PRE_511260_TARGET_WEIGHTS: dict[str, float] = {
    "510300.SH": 0.075,
    "510500.SH": 0.075,
    "513500.SH": 0.075,
    "513100.SH": 0.075,
    "511010.SH": 0.55,
    "518880.SH": 0.075,
    "510170.SH": 0.075,
}

TARGET_WEIGHT_SCHEDULE: dict[str, dict[str, float]] = {
    "2017-08-24": TARGET_WEIGHTS,
}


def _target_weight_plan(weights: dict[str, float]) -> TargetWeightPlan:
    return validate_target_weights(
        weights,
        construction={
            "mode": "fixed_weight",
            "rebalance_frequency": "month_start",
            "normalize_weights": False,
        },
    )


TARGET_WEIGHT_PLAN = _target_weight_plan(TARGET_WEIGHTS)
TARGET_WEIGHT_SCHEDULE_PLANS: dict[str, TargetWeightPlan] = {
    date: _target_weight_plan(weights)
    for date, weights in TARGET_WEIGHT_SCHEDULE.items()
}

ASSET_NAMES: dict[str, str] = {
    "510300.SH": "沪深300ETF华泰柏瑞",
    "510500.SH": "中证500ETF",
    "513500.SH": "博时标普500ETF(QDII)",
    "513100.SH": "国泰纳斯达克100ETF(QDII)",
    "511010.SH": "国泰上证5年期国债ETF",
    "511260.SH": "国泰上证10年期国债ETF",
    "518880.SH": "华安易富黄金ETF",
    "510170.SH": "国联安上证大宗商品股票ETF",
}


class Strategy(BaseStrategy):
    """Metadata module for the global ETF monthly fixed-rebalance allocation.

    Run with portfolio.engine=fixed_rebalance. The engine consumes
    fixed_rebalance.target_weights directly and skips this trade function.
    """

    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "fixed_rebalance",
        "top_n": 1,
        "sort_spec": ["-fixed_rebalance"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "asset_class": "global_etf_static_allocation",
        "rebalance_frequency": "month_start",
        "target_weights": TARGET_WEIGHTS,
        "pre_511260_target_weights": PRE_511260_TARGET_WEIGHTS,
        "target_weight_schedule": TARGET_WEIGHT_SCHEDULE,
        "asset_names": ASSET_NAMES,
    }
    TARGET_WEIGHT_PLAN = TARGET_WEIGHT_PLAN
    TARGET_WEIGHT_SCHEDULE_PLANS = TARGET_WEIGHT_SCHEDULE_PLANS
    STRATEGY_DESCRIPTION = {
        "title": "全球ETF月初再平衡",
        "summary": "股票30%、5年国债15%、10年国债40%、黄金7.5%、大宗商品7.5%的固定权重ETF组合。",
        "execution": "每月首个有行情交易日按目标权重再平衡，默认开盘价成交、收盘价估值。",
        "proxy_rule": "511260.SH 有行情前，将其40%长期国债权重并入 511010.SH；511260.SH 有行情后按月初再平衡切回原权重。",
    }
