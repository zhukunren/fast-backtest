"""Regression-channel trend quality and mean re-entry into fitted leaders."""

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
    "name": "goal_2024_3x3_seed93_regression_channel_reentry",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "A high-fit positive 60-session log-price trend may resume after a temporary close below its fitted regression line and a subsequent close reclaim, especially when broad participation is improving.",
    "alternative": "A shorter 40-session fit could adapt faster but may classify noisy swings as persistent trends.",
}


def _fit_channel(df: pd.DataFrame) -> pd.DataFrame:
    """Compute causal rolling OLS trend line and fit quality by stock."""
    pieces: list[pd.DataFrame] = []
    window = 60
    x = np.arange(window, dtype=float)
    x_centered = x - x.mean()
    sxx = float(np.dot(x_centered, x_centered))
    reverse_weights = x_centered[::-1]
    for _, group in df.groupby("stock_code", sort=False, observed=True):
        price = pd.to_numeric(group["close"], errors="coerce").to_numpy(dtype=float)
        log_price = np.log(np.where(price > 0, price, np.nan))
        fitted = np.full(len(group), np.nan, dtype=float)
        slope_values = np.full(len(group), np.nan, dtype=float)
        r_squared = np.full(len(group), np.nan, dtype=float)
        resid_z = np.full(len(group), np.nan, dtype=float)
        resid_sd_values = np.full(len(group), np.nan, dtype=float)
        if len(group) >= window and np.isfinite(log_price).all():
            numerator = np.convolve(log_price, reverse_weights, mode="valid")
            log_series = pd.Series(log_price)
            sums = log_series.rolling(window, min_periods=window).sum().to_numpy()[window - 1 :]
            squares = (log_series * log_series).rolling(window, min_periods=window).sum().to_numpy()[window - 1 :]
            mean_y = sums / window
            slope = numerator / sxx
            sst = np.maximum(squares - (sums * sums / window), 0.0)
            sse = np.maximum(sst - (numerator * numerator / sxx), 0.0)
            fit_r2 = np.where(sst > 0, 1.0 - sse / sst, np.nan)
            current_fit = mean_y + slope * x.mean()
            residual_sd = np.sqrt(np.maximum(sse / (window - 2), 1e-12))
            current_resid_z = (log_price[window - 1 :] - current_fit) / residual_sd
            start = window - 1
            fitted[start:] = current_fit
            slope_values[start:] = slope
            r_squared[start:] = fit_r2
            resid_z[start:] = current_resid_z
            resid_sd_values[start:] = residual_sd
        pieces.append(
            pd.DataFrame(
                {
                    "fit_log60": fitted,
                    "slope_log60": slope_values,
                    "r2_fit60": r_squared,
                    "resid_z60": resid_z,
                    "resid_sd60": resid_sd_values,
                },
                index=group.index,
            )
        )
    return pd.concat(pieces).reindex(df.index)


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by_stock = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    fit = _fit_channel(df)
    slope = fit["slope_log60"]
    fit_r2 = fit["r2_fit60"]
    residual_z = fit["resid_z60"]
    residual_sd = fit["resid_sd60"]
    fit_log = fit["fit_log60"]
    fit_line = np.exp(fit_log)
    prev_fit_line = fit_line.groupby(df["stock_code"], sort=False).shift(1)
    prev_residual_z = residual_z.groupby(df["stock_code"], sort=False).shift(1)
    r20 = by_stock["close"].pct_change(20)
    ma20 = by_stock["close"].transform(lambda s: s.rolling(20, min_periods=18).mean())
    ma50 = by_stock["close"].transform(lambda s: s.rolling(50, min_periods=45).mean())
    prev_close = by_stock["close"].shift(1)
    prior_peak60 = by_stock["close"].transform(lambda s: s.shift(1).rolling(60, min_periods=45).max())
    day_range = (high - low).where((high - low) > 0.0)
    close_location = (close - low) / day_range
    breadth_source = pd.DataFrame(
        {"trade_date": df["trade_date"], "above20": (close > ma20).astype(float), "r1": by_stock["close"].pct_change(1)}
    )
    breadth = breadth_source.groupby("trade_date", sort=False).agg(
        breadth20=("above20", "mean"), median_r1=("r1", "median")
    )
    breadth["breadth_delta5"] = breadth["breadth20"] - breadth["breadth20"].shift(5)
    slope_rank = pd.Series(slope, index=df.index).groupby(df["trade_date"], sort=False).rank(pct=True)
    out["close_price"] = close.to_numpy()
    out["prev_close"] = prev_close.to_numpy()
    out["fit_line60"] = np.asarray(fit_line)
    out["fit_resid_z60"] = residual_z.to_numpy()
    out["fit_resid_sd60"] = residual_sd.to_numpy()
    out["prev_fit_line60"] = np.asarray(prev_fit_line)
    out["prev_resid_z60"] = prev_residual_z.to_numpy()
    out["slope_log60"] = slope.to_numpy()
    out["r2_fit60"] = fit_r2.to_numpy()
    out["ma20"] = ma20.to_numpy()
    out["ma50"] = ma50.to_numpy()
    out["drawdown60"] = (close / prior_peak60 - 1.0).to_numpy()
    out["close_location"] = close_location.to_numpy()
    out["slope_rank60"] = slope_rank.to_numpy()
    out["r20"] = r20.to_numpy()
    out["breadth20"] = df["trade_date"].map(breadth["breadth20"]).to_numpy()
    out["breadth_delta5"] = df["trade_date"].map(breadth["breadth_delta5"]).to_numpy()
    out["median_r1"] = df["trade_date"].map(breadth["median_r1"]).to_numpy()
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    close = pd.to_numeric(out["close_price"], errors="coerce")
    market_ok = (out["breadth20"] > 0.48) & (out["breadth_delta5"] > -0.01)
    trend_quality = (out["slope_log60"] > 0.0008) & (out["r2_fit60"] >= 0.35) & (out["r20"] > 0.02)
    trend_position = (close > out["ma20"]) & (out["ma20"] > out["ma50"])
    prior_undercut = out["prev_resid_z60"] <= -0.45
    line_reclaim = (close > out["fit_line60"]) & (out["prev_close"] <= out["prev_fit_line60"])
    buy = (
        (
            market_ok
            & trend_quality
            & trend_position
            & prior_undercut
            & line_reclaim
            & (out["fit_resid_z60"] >= 0.0)
            & (out["close_location"] > 0.70)
        )
        .fillna(False)
        .astype(bool)
    )
    fit_line_stop = close < out["fit_line60"] * np.exp(-1.5 * out["fit_resid_sd60"])
    trend_failure = (close < out["ma50"]) | ((out["slope_log60"] < 0) & (out["r20"] < 0))
    peak_failure = out["drawdown60"] <= -0.18
    sell = (fit_line_stop | trend_failure | peak_failure).fillna(False).astype(bool)
    out["candidate_priority"] = (
        0.42 * out["slope_rank60"].fillna(0.0)
        + 0.25 * out["r2_fit60"].fillna(0.0)
        + 0.18 * out["close_location"].fillna(0.0)
        + 0.15 * out["fit_resid_z60"].clip(0.0, 2.0).fillna(0.0) / 2.0
    )
    return buy, sell, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
