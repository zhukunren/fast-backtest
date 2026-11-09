from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    apply_guardrails,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "daily_trend_momentum",
    "hypothesis": "中期相对动量与均线趋势确认结合市场状态及波动过滤，争取降低追涨和弱市持仓风险。",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": {
        "source": "runtime",
        "locked": False,
        "notes": "使用运行时提供的股票池；策略不自行改变股票池。",
    },
    "expected_market_regimes": ["趋势上行", "震荡", "趋势下行"],
    "validation": {"train_period": ["2020-01-01", "2023-12-31"], "test_period": ["2024-01-01", "2026-10-13"]},
    "sort_spec": ["-momentum_priority", "-momentum_60"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "source_col": "momentum_60",
            "output_col": "momentum_60_rank",
            "pct_col": "momentum_60_pct_rank",
            "count_col": "momentum_60_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_return_1",
            "output_col": "market_mean_return_1",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_return_20",
            "output_col": "market_mean_return_20",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["momentum", "trend", "volatility", "market_regime"],
    "risk_profile": "trend_following",
}

STRATEGY_DESCRIPTION = {
    "entry": "趋势、60日及120日动量、横截面相对强度、波动和市场环境共同筛选买入候选。",
    "exit": "收盘价跌破50日均线、60日动量转弱或市场20日平均收益显著为负时产生退出意图。",
    "ranking": "候选按横截面60日动量百分位与波动调整动量排序，排序值为有限数值。",
    "risk": "只使用截至当日收盘可知的数据；成交、持仓、交易成本和净值由 slot_broker 管理。",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    grouped = out.groupby("stock_code", sort=False)
    returns_1 = grouped["close"].pct_change(1)

    out["momentum_20"] = grouped["close"].pct_change(20)
    out["momentum_60"] = grouped["close"].pct_change(60)
    out["momentum_120"] = grouped["close"].pct_change(120)
    out["ma_20"] = grouped["close"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["ma_50"] = grouped["close"].transform(lambda values: values.rolling(50, min_periods=50).mean())
    out["volatility_20"] = returns_1.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.rolling(20, min_periods=20).std(ddof=0)
    )
    out["prior_high_20"] = grouped["high"].transform(lambda values: values.shift(1).rolling(20, min_periods=20).max())
    out["mf_return_1"] = returns_1
    out["mf_return_20"] = grouped["close"].pct_change(20)
    return out.sort_index(kind="mergesort")


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    momentum_20 = pd.to_numeric(out["momentum_20"], errors="coerce")
    momentum_60 = pd.to_numeric(out["momentum_60"], errors="coerce")
    momentum_120 = pd.to_numeric(out["momentum_120"], errors="coerce")
    ma_20 = pd.to_numeric(out["ma_20"], errors="coerce")
    ma_50 = pd.to_numeric(out["ma_50"], errors="coerce")
    volatility_20 = pd.to_numeric(out["volatility_20"], errors="coerce")
    momentum_pct = pd.to_numeric(out["momentum_60_pct_rank"], errors="coerce")
    market_mean_20 = pd.to_numeric(out["market_mean_return_20"], errors="coerce")
    close = pd.to_numeric(out["close"], errors="coerce")

    history_ok = (
        momentum_20.notna()
        & momentum_60.notna()
        & momentum_120.notna()
        & ma_20.notna()
        & ma_50.notna()
        & volatility_20.notna()
        & momentum_pct.notna()
        & market_mean_20.notna()
    )
    trend_ok = (ma_20 > ma_50) & (close > ma_20)
    momentum_ok = (momentum_60 > 0.0) & (momentum_120 > 0.0)
    relative_strength_ok = momentum_pct <= 0.35
    volatility_ok = (volatility_20 < 0.08) & (momentum_20 <= 0.35)
    market_ok = market_mean_20 >= 0.0

    buy_cond = (history_ok & trend_ok & momentum_ok & relative_strength_ok & volatility_ok & market_ok).fillna(False)
    sell_cond = ((close < ma_50) | (momentum_60 < -0.05) | (market_mean_20 < -0.02)).fillna(False)

    safe_volatility = volatility_20.clip(lower=0.01, upper=0.08)
    risk_adjusted_momentum = (0.65 * momentum_60 + 0.35 * momentum_120) / safe_volatility
    priority = 0.75 * (1.0 - momentum_pct) + 0.25 * risk_adjusted_momentum.clip(-5.0, 5.0) / 5.0
    out["momentum_priority"] = priority.replace([np.inf, -np.inf], np.nan).fillna(-1.0e9).astype(float)
    out.loc[~buy_cond, "momentum_priority"] = -1.0e9
    return apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="daily_trend_momentum",
    input_names=("high", "close"),
    output_names=(
        "momentum_20",
        "momentum_60",
        "momentum_120",
        "ma_20",
        "ma_50",
        "volatility_20",
        "prior_high_20",
        "mf_return_1",
        "mf_return_20",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
