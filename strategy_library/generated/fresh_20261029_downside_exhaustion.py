"""独立研究：短期卖压衰减后的价格修复。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "fresh_20261029_downside_exhaustion",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "float_share",
        "net_mf_amount",
    ],
    "price_columns": ["amount", "float_share", "net_mf_amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "method": "median",
            "source_col": "de_r20",
            "output_col": "de_market_r20",
            "sample": {"population": "eligible"},
        },
        {"method": "median", "source_col": "de_r5", "output_col": "de_market_r5", "sample": {"population": "eligible"}},
        {"method": "median", "source_col": "de_r1", "output_col": "de_market_r1", "sample": {"population": "eligible"}},
    ],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "连续短跌后的卖压衰减可形成短期均值修复，使用量价自身历史及合格股票池的当日中位跌幅。",
    "alternative": "可替代方案为等待突破确认；本轮先考察跌后修复，避免追高但承担下跌延续风险。",
    "measurement": "20240101-20261029；行情截至20261028；300/301/688；legacy；3x3；沿用配置交易费用和盘后卖出假设。",
    "iteration": "恐慌持有延长后收益-23.99%、回撤45.44%，不能只依赖市场急跌。改检验低报价、低换手股票的温和回调修复，股票价位1.5-8元，使用真实流通股本计算换手率；代价是公司质量和流动性尾部风险。",
}
STRATEGY_LIMITS = {}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    work = df.sort_values(["stock_code", "trade_date"], kind="stable").copy()
    group = work.groupby("stock_code", sort=False)
    close = work["close"]
    for n in (1, 3, 5, 10, 20, 60):
        work[f"de_r{n}"] = close / group["close"].shift(n) - 1.0
    for n in (3, 5, 20):
        work[f"de_ma{n}"] = group["close"].transform(lambda x: x.rolling(n, min_periods=n).mean())
    work["de_turnover"] = work["volume"] / (work["float_share"] * 100.0).replace(0, np.nan)
    work["de_flow_ratio"] = work["net_mf_amount"] * 10.0 / work["amount"].replace(0, np.nan)
    work["de_amount20"] = group["amount"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    work["de_vratio"] = work["volume"] / group["volume"].transform(
        lambda x: x.rolling(10, min_periods=10).mean()
    ).replace(0, np.nan)
    work["de_volatility"] = (
        work.groupby("stock_code", sort=False)["de_r1"]
        .transform(lambda x: x.rolling(20, min_periods=20).std())
        .clip(lower=0.01)
    )
    work["de_location"] = (close - work["low"]) / (work["high"] - work["low"]).replace(0, np.nan)
    work["de_lower_wick"] = (np.minimum(work["open"], close) - work["low"]) / group["close"].shift(1)
    work["de_r1_lag"] = work.groupby("stock_code", sort=False)["de_r1"].shift(1)
    work["de_volume_lag"] = group["volume"].shift(1)
    work["de_wick_lag"] = work.groupby("stock_code", sort=False)["de_lower_wick"].shift(1)
    work["de_low_lag"] = group["low"].shift(1)
    work["de_prev_low5"] = group["low"].transform(lambda x: x.rolling(5, min_periods=5).min().shift(1))
    work["de_age"] = group.cumcount()
    cols = ["trade_date", "stock_code"] + [c for c in work.columns if c.startswith("de_")]
    return work.loc[df.index, cols].copy()


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["de_age"] >= 60)
        & (out["close"] >= 1.5)
        & (out["close"] <= 8.0)
        & (out["amount"] >= 10000)
        & (out["de_turnover"] > 0.003)
        & (out["de_turnover"] < 0.03)
        & (out["de_r3"] < -0.03)
        & (out["de_r1"] < -0.01)
        & (out["de_market_r5"] > -0.08)
    ).fillna(False)
    sell = ((out["close"] > out["de_ma5"] * 1.01) | (out["de_r1"] > 0.04) | (out["de_market_r5"] < -0.08)).fillna(False)
    out["candidate_priority"] = (
        (-out["close"] - 10.0 * out["de_turnover"]).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    )
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
