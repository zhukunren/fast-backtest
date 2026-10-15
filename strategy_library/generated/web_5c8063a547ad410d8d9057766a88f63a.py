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
    "name": "ashare_low_vol_trend_stop",
    "hypothesis": "中期上升趋势中的低波动股票可能具有较好的风险收益特征；近期高点回撤与趋势破坏规则用于控制损失。",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "low_volatility_trend",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["trend", "momentum", "volatility", "trailing_stop"],
    "risk_profile": "conservative",
}

STRATEGY_DESCRIPTION = {
    "entry": "买入候选须满足20/60日均线趋势、正向中期收益及20日低波动过滤。",
    "exit": "收盘价较此前20个交易日最高价回撤至少8%、趋势破坏或波动率超过阈值时产生退出意图。",
    "risk": "slot_broker按3乘2配置最多六个组合槽位；策略不维护账户状态，成交、现金、费用和净值由引擎管理。",
}
STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """生成股票内因果特征，并保留panel键供共享特征计划校验。"""
    out = df.copy()
    grouped = out.groupby("stock_code", sort=False)
    close = pd.to_numeric(out["close"], errors="coerce")
    high = pd.to_numeric(out["high"], errors="coerce")
    close_grouped = close.groupby(out["stock_code"], sort=False)
    high_grouped = high.groupby(out["stock_code"], sort=False)

    out["ret_1"] = close_grouped.pct_change(1, fill_method=None)
    out["ret_5"] = close_grouped.pct_change(5, fill_method=None)
    out["ret_20"] = close_grouped.pct_change(20, fill_method=None)
    out["ret_60"] = close_grouped.pct_change(60, fill_method=None)
    out["ma_20"] = close.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    out["ma_60"] = close.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.rolling(60, min_periods=60).mean()
    )
    out["volatility_20"] = out.groupby("stock_code", sort=False)["ret_1"].transform(
        lambda values: values.rolling(20, min_periods=20).std(ddof=0)
    )
    downside = out["ret_1"].clip(upper=0.0).pow(2)
    out["downside_volatility_20"] = downside.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.rolling(20, min_periods=20).mean().pow(0.5)
    )
    out["prior_high_20"] = high_grouped.transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).max()
    )
    out["drawdown_from_prior_high"] = (
        close / out["prior_high_20"] - 1.0
    ).replace([np.inf, -np.inf], np.nan)

    return out.loc[:, [
        "stock_code",
        "trade_date",
        "ret_1",
        "ret_5",
        "ret_20",
        "ret_60",
        "ma_20",
        "ma_60",
        "volatility_20",
        "downside_volatility_20",
        "prior_high_20",
        "drawdown_from_prior_high",
    ]]


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close"], errors="coerce")
    ret_5 = pd.to_numeric(out["ret_5"], errors="coerce")
    ret_20 = pd.to_numeric(out["ret_20"], errors="coerce")
    ret_60 = pd.to_numeric(out["ret_60"], errors="coerce")
    ma_20 = pd.to_numeric(out["ma_20"], errors="coerce")
    ma_60 = pd.to_numeric(out["ma_60"], errors="coerce")
    volatility = pd.to_numeric(out["volatility_20"], errors="coerce")
    downside_volatility = pd.to_numeric(out["downside_volatility_20"], errors="coerce")
    drawdown = pd.to_numeric(out["drawdown_from_prior_high"], errors="coerce")

    history_ok = (
        np.isfinite(close)
        & np.isfinite(ret_5)
        & np.isfinite(ret_20)
        & np.isfinite(ret_60)
        & np.isfinite(ma_20)
        & np.isfinite(ma_60)
        & np.isfinite(volatility)
        & np.isfinite(downside_volatility)
    )
    buy_cond = (
        history_ok
        & (ma_20 > ma_60)
        & (close > ma_20)
        & (ret_20 > 0.0)
        & (ret_60 > 0.0)
        & (volatility <= 0.035)
    ).fillna(False)

    stop_hit = np.isfinite(drawdown) & (drawdown <= -0.08)
    sell_cond = (
        stop_hit
        | (np.isfinite(ma_20) & (close < ma_20))
        | (np.isfinite(ma_20) & np.isfinite(ma_60) & (ma_20 < ma_60))
        | (np.isfinite(volatility) & (volatility > 0.05))
    ).fillna(False)

    priority = (
        0.45 * ret_20.clip(lower=-0.30, upper=0.30)
        + 0.35 * ret_60.clip(lower=-0.50, upper=0.50)
        + 0.20 * ret_5.clip(lower=-0.15, upper=0.15)
        - 1.25 * volatility.clip(lower=0.0, upper=0.10)
        - 0.75 * downside_volatility.clip(lower=0.0, upper=0.10)
    )
    out["candidate_priority"] = priority.replace([np.inf, -np.inf], np.nan).fillna(-1e6).astype(float)
    out.loc[~buy_cond, "candidate_priority"] = -1e6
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
    graph_id="ashare_low_vol_trend_stop",
    input_names=("close", "high"),
    output_names=(
        "ret_1",
        "ret_5",
        "ret_20",
        "ret_60",
        "ma_20",
        "ma_60",
        "volatility_20",
        "downside_volatility_20",
        "prior_high_20",
        "drawdown_from_prior_high",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
