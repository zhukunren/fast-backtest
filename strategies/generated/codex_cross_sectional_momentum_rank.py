from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from core.signal_guardrails import finalize_signals, preprocess_ohlcv
from strategies.validation import validate_sort_spec_columns


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["+market_rank", "-cross_section_score"],
        "use_market_rank": True,
        "market_rank_feature_col": "cross_section_score",
        "market_rank_passthrough_cols": ["mom_20", "mom_60", "ma_20", "ma_60", "volume_ratio_20"],
        "market_rank_ascending": False,
        "portfolio_num_j": 5,
        "portfolio_num_i": 2,
        "risk_control": {
            "enable_nv": False,
            "enable_dd": False,
        },
    }

    @staticmethod
    def _attach_time_series_features(df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df.copy())
        df["ret_1"] = df["close"].pct_change(1)
        df["mom_20"] = df["close"].pct_change(20)
        df["mom_60"] = df["close"].pct_change(60)
        df["ma_20"] = df["close"].rolling(20, min_periods=20).mean()
        df["ma_60"] = df["close"].rolling(60, min_periods=60).mean()
        df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
        df["volume_ma_20"] = df["volume"].rolling(20, min_periods=20).mean()
        df["volume_ratio_20"] = (df["volume"] / df["volume_ma_20"]).replace([np.inf, -np.inf], np.nan)
        return df

    @staticmethod
    def _attach_cross_section_score(df: pd.DataFrame) -> pd.DataFrame:
        trend_strength = (df["close"] / df["ma_60"] - 1.0).replace([np.inf, -np.inf], np.nan)
        volume_confirm = (df["volume_ratio_20"] - 1.0).replace([np.inf, -np.inf], np.nan)
        raw_score = (
            0.45 * df["mom_20"].clip(lower=-0.35, upper=0.60)
            + 0.25 * df["mom_60"].clip(lower=-0.50, upper=1.00)
            + 0.20 * trend_strength.clip(lower=-0.30, upper=0.50)
            + 0.10 * volume_confirm.clip(lower=-0.50, upper=2.00)
            - 0.35 * df["vol_20"].clip(lower=0.00, upper=0.12)
        )
        df["cross_section_score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
        return df

    def build_panel_features(self, panel: pd.DataFrame) -> pd.DataFrame:
        panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
        for col in ("close", "volume"):
            panel[col] = pd.to_numeric(panel[col], errors="raise")

        g = panel.groupby("stock_code", sort=False)
        panel["ret_1"] = g["close"].pct_change(1)
        panel["mom_20"] = g["close"].pct_change(20)
        panel["mom_60"] = g["close"].pct_change(60)
        panel["ma_20"] = g["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
        panel["ma_60"] = g["close"].transform(lambda s: s.rolling(60, min_periods=60).mean())
        panel["vol_20"] = g["ret_1"].transform(lambda s: s.rolling(20, min_periods=20).std())
        panel["volume_ma_20"] = g["volume"].transform(lambda s: s.rolling(20, min_periods=20).mean())
        panel["volume_ratio_20"] = (panel["volume"] / panel["volume_ma_20"]).replace([np.inf, -np.inf], np.nan)
        return self._attach_cross_section_score(panel)

    def build_market_features(self, df: pd.DataFrame) -> pd.DataFrame:
        required_feature_cols = {
            "cross_section_score",
            "mom_20",
            "mom_60",
            "ma_20",
            "ma_60",
            "volume_ratio_20",
        }
        if not required_feature_cols.issubset(df.columns):
            df = self._attach_time_series_features(df)
            df = self._attach_cross_section_score(df)
        return df.loc[
            :,
            [
                "trade_date",
                "stock_code",
                "cross_section_score",
                "mom_20",
                "mom_60",
                "ma_20",
                "ma_60",
                "volume_ratio_20",
            ],
        ].copy()

    @staticmethod
    def _numeric_series(df: pd.DataFrame, column: str, default: float) -> pd.Series:
        if column in df.columns:
            raw = df[column]
        else:
            raw = pd.Series(default, index=df.index)
        return pd.to_numeric(raw, errors="coerce")

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        required_feature_cols = {
            "cross_section_score",
            "mom_20",
            "mom_60",
            "ma_20",
            "ma_60",
            "volume_ratio_20",
        }
        if not required_feature_cols.issubset(df.columns):
            feature_df = self.build_market_features(df)
            drop_cols = [col for col in required_feature_cols if col in df.columns]
            if drop_cols:
                df = df.drop(columns=drop_cols)
            df = df.merge(feature_df, on=["trade_date", "stock_code"], how="left", sort=False)
        df["cross_section_score"] = pd.to_numeric(df["cross_section_score"], errors="coerce").fillna(-1e9).astype(float)

        rank_count = self._numeric_series(df, "market_rank_count", 1.0).fillna(1.0).clip(lower=1.0)
        market_rank = self._numeric_series(df, "market_rank", 1.0).fillna(rank_count + 1.0)
        if "market_rank" not in df.columns:
            df["market_rank"] = market_rank
        if "market_rank_count" not in df.columns:
            df["market_rank_count"] = rank_count
        if "market_pct_rank" not in df.columns:
            df["market_pct_rank"] = (market_rank / rank_count).clip(lower=0.0, upper=1.0)

        buy_rank_cutoff = (rank_count * 0.15).clip(lower=1.0)
        hold_rank_cutoff = (rank_count * 0.35).clip(lower=1.0)

        top_rank = market_rank <= buy_rank_cutoff
        still_competitive = market_rank <= hold_rank_cutoff
        trend_ok = (df["close"] > df["ma_20"]) & (df["ma_20"] > df["ma_60"])
        momentum_ok = df["mom_20"] > 0.02
        liquidity_ok = df["volume_ratio_20"] > 0.80

        buy_cond = top_rank & trend_ok & momentum_ok & liquidity_ok
        sell_cond = (~still_competitive) | (df["close"] < df["ma_20"]) | (df["mom_20"] < -0.05) | (df["ma_20"] < df["ma_60"])

        df = finalize_signals(df, buy_cond.fillna(False), sell_cond.fillna(False))
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
