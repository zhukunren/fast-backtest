"""Dynamic target-weight strategy with market timing, cross-sectional ranking, and time-series indicators."""
from __future__ import annotations

import math
from typing import Mapping

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    TargetWeightContext,
)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "timing_cross_section_target_weight",
    "hypothesis": (
        "Market breadth timing controls portfolio risk-on/off cash exposure, "
        "while time-series trend filters and cross-sectional risk-adjusted momentum "
        "select and weight leading equities with inverse-volatility sizing."
    ),
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": {"source": "runtime", "filters": {"exclude_bj": True}},
    "validation": {
        "purpose": "dynamic_target_weight_timing_cross_section",
        "train_period": ["2023-01-01", "2024-12-31"],
        "test_period": ["2025-01-01", "2026-06-30"],
        "future_prediction_claim": False,
    },
    "expected_market_regimes": ["trend", "range_bound", "risk_off"],
    "portfolio_construction": {
        "mode": "target_weight",
        "allocation_method": "custom",
        "target_exposure": 0.8,
        "max_single_weight": 0.25,
        "max_positions": 5,
        "decision_timing": "close",
        "execution_timing": "next_open",
        "retry_policy": "next_session",
    },
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "portfolio_strategy",
    "timeframe": "daily",
    "portfolio_semantics": "absolute_target_weight",
}

STRATEGY_DESCRIPTION = {
    "timing": "Market breadth (percentage of stocks above 20-day MA) regulates gross exposure (0% / 40% / 80%).",
    "time_series": "20-day momentum and 20-day return volatility computed individually per stock.",
    "cross_section": "Cross-sectional ranking of risk-adjusted momentum (Mom/Vol) and inverse-volatility weighting.",
    "risk": "Automatic liquidation to cash on market breakdown, single-stock cap 25%, max 5 positions.",
}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    TARGET_WEIGHT_INPUT_FIELDS = (
        "momentum_20",
        "volatility_20",
        "trend_ok",
        "market_breadth",
    )

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        """Compute time-series indicators and cross-sectional market breadth across the panel."""
        close = np.asarray(panel.column("close"), dtype=float)
        stock_code = np.asarray(panel.column("stock_code"))
        trade_date = pd.to_datetime(panel.column("trade_date"))

        df = pd.DataFrame({
            "trade_date": trade_date,
            "stock_code": stock_code,
            "close": close,
        })

        # --- 1. 时序指标（Time-Series Indicators）---
        # 个股 20 日收益率（动量）
        grouped = df.groupby("stock_code", sort=False)["close"]
        df["ret_1"] = grouped.pct_change(fill_method=None)
        df["momentum_20"] = grouped.pct_change(20, fill_method=None)

        # 个股 20 日均线与趋势状态
        df["ma20"] = grouped.transform(lambda s: s.rolling(20, min_periods=20).mean())
        df["trend_ok"] = (df["close"] > df["ma20"]) & np.isfinite(df["ma20"])

        # 个股 20 日日收益率波动率（滚动标准差）
        df["volatility_20"] = df.groupby("stock_code", sort=False)["ret_1"].transform(
            lambda s: s.rolling(20, min_periods=20).std()
        )

        # --- 2. 全市场择时指标（Market Timing: 市场宽度）---
        # 同一交易日中，站上 20 日均线的股票比例（全市场横截面聚合）
        date_breadth = df.groupby("trade_date")["trend_ok"].transform("mean")
        df["market_breadth"] = date_breadth

        return FeatureBatch(columns={
            "momentum_20": np.nan_to_num(df["momentum_20"].to_numpy(dtype=float), nan=0.0),
            "volatility_20": np.nan_to_num(df["volatility_20"].to_numpy(dtype=float), nan=0.0),
            "trend_ok": df["trend_ok"].to_numpy(dtype=bool),
            "market_breadth": np.nan_to_num(df["market_breadth"].to_numpy(dtype=float), nan=0.0),
        })

    def build_target_weights(self, context: TargetWeightContext) -> Mapping[str, float] | None:
        """
        收盘后决策函数：
        根据全市场择时状态调节总敞口，按横截面风险调整动量选股，并按逆波动率分配权重。
        """
        slice_df = context.market_slice
        if slice_df.empty or "market_breadth" not in slice_df.columns:
            return {}

        # -------------------------------------------------------------
        # 1. 择时判断（Market Timing Regime）
        # -------------------------------------------------------------
        breadth = float(slice_df["market_breadth"].iloc[0])

        # 空头风险规避：站上 20 日线股票不足 20%，全市场极度弱势 -> 全额空仓（100% 现金）
        if breadth < 0.20:
            return {}

        # 震荡防御区间：20% <= 宽度 < 40% -> 半仓防守（总敞口 40%）
        if breadth < 0.40:
            target_exposure = 0.40
        else:
            # 多头进取区间：宽度 >= 40% -> 正常运作（总敞口 80%，保留 20% 现金缓冲）
            target_exposure = 0.80

        # -------------------------------------------------------------
        # 2. 候选池过滤（Candidate Filtering）
        # -------------------------------------------------------------
        # 必须同时满足：当日行情可用、具备新买入资格（非ST/非黑名单）、处于个股多头趋势、波动率与动量有效
        eligible_mask = (
            slice_df.get("quote_available", True)
            & slice_df.get("new_buy_eligible", True)
            & slice_df["trend_ok"]
            & (slice_df["volatility_20"] > 1e-4)
            & (slice_df["momentum_20"] > 0)
        )
        candidates = slice_df.loc[eligible_mask].copy()
        if candidates.empty:
            return {}

        # -------------------------------------------------------------
        # 3. 横截面特征排序（Cross-Sectional Ranking）
        # -------------------------------------------------------------
        # 计算横截面夏普动量（风险调整后动量）：Score = Momentum / Volatility
        candidates["cs_score"] = candidates["momentum_20"] / candidates["volatility_20"]

        # 截取横截面评分最高的 Top 5 标的
        top_candidates = candidates.sort_values(
            by=["cs_score", "stock_code"], ascending=[False, True]
        ).head(5)

        # -------------------------------------------------------------
        # 4. 横截面逆波动率分配（Inverse-Volatility Allocation）
        # -------------------------------------------------------------
        # 波动率越小的股票配置权重越高，平滑组合风险
        inv_vol = 1.0 / top_candidates["volatility_20"].to_numpy(dtype=float)
        inv_vol_sum = float(inv_vol.sum())
        if not math.isfinite(inv_vol_sum) or inv_vol_sum <= 0:
            return {}

        raw_weights = (inv_vol / inv_vol_sum) * target_exposure

        # 施加单票最大持仓上限（max_single_weight = 0.25）截断
        max_single = 0.25
        final_weights: dict[str, float] = {}
        for code, w in zip(top_candidates["stock_code"], raw_weights):
            capped_weight = round(min(float(w), max_single), 4)
            if capped_weight > 0:
                final_weights[str(code).strip().upper()] = capped_weight

        return final_weights
