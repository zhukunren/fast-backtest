"""以滚动 beta 调整后的超额收益寻找相对全市场的稳定强势。"""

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
    "feature_scope": "cross_section",
    "name": "beta_adjusted_residual_strength_seed101",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "buy_logic": "用全股票截面的等权日收益构造市场代理，以个股截至前一交易日的60日滚动 beta 估计计算当日残差收益，再累计20/60日残差并衡量残差方向一致性。只在价格趋势仍为正时买入市场调整后持续超额强势的股票，按残差收益、残差效率和一致性排序。相较原始动量，此法试图剔除共同市场涨跌的影响；股票池等权代理不能替代正式基准指数。"
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    close = df["close"].astype(float)
    stock_ret = grouped["close"].pct_change()
    ret20 = close / grouped["close"].shift(20).astype(float) - 1.0
    ret60 = close / grouped["close"].shift(60).astype(float) - 1.0
    ma20 = grouped["close"].transform(lambda x: x.rolling(20, min_periods=20).mean())
    ma60 = grouped["close"].transform(lambda x: x.rolling(60, min_periods=60).mean())

    daily_market = (
        pd.DataFrame({"trade_date": df["trade_date"], "stock_ret": stock_ret})
        .groupby("trade_date", sort=True)["stock_ret"]
        .mean()
    )
    market_ret = df["trade_date"].map(daily_market)
    market_mean60 = market_ret.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(60, min_periods=55).mean()
    )
    stock_mean60 = stock_ret.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(60, min_periods=55).mean()
    )
    cross_mean60 = (
        (stock_ret * market_ret)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda x: x.rolling(60, min_periods=55).mean())
    )
    market_square_mean60 = (
        (market_ret * market_ret)
        .groupby(df["stock_code"], sort=False)
        .transform(lambda x: x.rolling(60, min_periods=55).mean())
    )
    covariance = cross_mean60 - stock_mean60 * market_mean60
    market_variance = market_square_mean60 - market_mean60 * market_mean60
    beta_trailing = covariance / market_variance.where(market_variance > 1e-8)
    beta_prior = beta_trailing.groupby(df["stock_code"], sort=False).shift(1).clip(-1.0, 3.0)
    residual = stock_ret - beta_prior * market_ret
    residual20 = residual.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(20, min_periods=18).sum())
    residual60 = residual.groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(60, min_periods=55).sum())
    residual_vol20 = residual.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(20, min_periods=18).std()
    )
    positive_residual20 = (
        residual.gt(0.0).groupby(df["stock_code"], sort=False).transform(lambda x: x.rolling(20, min_periods=18).mean())
    )
    alpha_efficiency = residual20 / (
        residual.abs()
        .groupby(df["stock_code"], sort=False)
        .transform(lambda x: x.rolling(20, min_periods=18).sum())
        .replace(0.0, np.nan)
    )
    risk_adjusted_alpha = residual20 / residual_vol20.replace(0.0, np.nan)
    market_ret20 = market_ret.groupby(df["stock_code"], sort=False).transform(
        lambda x: x.rolling(20, min_periods=18).sum()
    )

    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["market_ret20"] = market_ret20
    out["beta_prior"] = beta_prior
    out["residual20"] = residual20
    out["residual60"] = residual60
    out["residual_vol20"] = residual_vol20
    out["positive_residual20"] = positive_residual20
    out["alpha_efficiency"] = alpha_efficiency
    out["risk_adjusted_alpha"] = risk_adjusted_alpha

    by_date = out.groupby("trade_date", sort=False)
    out["rank_residual20"] = by_date["residual20"].rank(method="average", pct=True)
    out["rank_residual60"] = by_date["residual60"].rank(method="average", pct=True)
    out["rank_efficiency"] = by_date["alpha_efficiency"].rank(method="average", pct=True)
    out["rank_risk_adjusted"] = by_date["risk_adjusted_alpha"].rank(method="average", pct=True)
    out["rank_persistence"] = by_date["positive_residual20"].rank(method="average", pct=True)
    out["priority"] = (
        out["rank_residual20"] * 0.24
        + out["rank_residual60"] * 0.22
        + out["rank_efficiency"] * 0.18
        + out["rank_risk_adjusted"] * 0.18
        + out["rank_persistence"] * 0.18
    )
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    buy = (
        (out["residual20"] > 0.08)
        & (out["residual60"] > 0.15)
        & (out["risk_adjusted_alpha"] > 0.70)
        & (out["positive_residual20"] > 0.58)
        & (out["ret20"] > 0.10)
        & (out["close"] > out["ma20"] * 1.01)
        & (out["ma20"] > out["ma60"] * 1.02)
    ).fillna(False)
    sell = ((out["close"] < out["ma20"] * 0.98) | (out["residual20"] < -0.04) | (out["ret20"] < -0.10)).fillna(False)
    return buy.astype(bool), sell.astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
