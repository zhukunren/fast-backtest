from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_BUY,
    DIRECTION_NONE,
    DIRECTION_SELL,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)
from strategies.base import BaseStrategy
from trading.signal_guardrails import finalize_signals, preprocess_ohlcv
from strategies.validation import validate_sort_spec_columns


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "top_n": 10,
        "sort_spec": ["+cross_section_rank", "-cross_section_score"],
        "use_market_features": True,
        "market_rank_specs": [
            {
                "feature_col": "cross_section_score",
                "rank_col": "cross_section_rank",
                "pct_col": "cross_section_pct_rank",
                "count_col": "cross_section_rank_count",
                "ascending": False,
            },
        ],
        "market_feature_passthrough_cols": ["mom_20", "mom_60", "ma_20", "ma_60", "volume_ratio_20"],
        "portfolio_num_j": 5,
        "portfolio_num_i": 2,
        "risk_control": {
            "enable_nv": False,
            "enable_dd": False,
        },
    }
    STRATEGY_SEMANTICS = {
        "strategy_type": "factor",
        "holding_period": "medium",
        "market": "A_share",
        "timeframe": "daily",
        "primary_signals": ["cross_section_momentum", "volume"],
        "risk_profile": "balanced",
    }
    STRATEGY_DESCRIPTION = {
        "entry": "横截面动量分数有效、市场排名靠前、动量为正且量能确认时进入候选池。",
        "exit": "市场排名跌出持有阈值、动量转弱或分数失效时退出候选。",
        "ranking": "按 cross_section_rank 升序并以 cross_section_score 作为次级排序参与 TopN 轮动。",
        "market_features": "build_market_features 生成 cross_section_score，框架按 market_rank_specs 注入 cross_section_rank/cross_section_pct_rank/cross_section_rank_count。",
        "risk": "成交、T+1、涨跌停/停牌/无量过滤、交易成本和风控由回测引擎处理。",
    }
    STRATEGY_LIMITS = {
        "max_indicators": 30,
        "max_conditions": 10,
        "max_rolling_window": 250,
        "max_rolling_calls": 35,
    }
    FEATURE_COLUMNS = (
        "cross_section_score",
        "mom_20",
        "mom_60",
        "ma_20",
        "ma_60",
        "volume_ratio_20",
    )
    RANK_COLUMNS = ("cross_section_rank", "cross_section_rank_count", "cross_section_pct_rank")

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
        if not set(self.FEATURE_COLUMNS).issubset(df.columns):
            df = self._attach_time_series_features(df)
            df = self._attach_cross_section_score(df)
        return df.loc[
            :,
            [
                "trade_date",
                "stock_code",
                *self.FEATURE_COLUMNS,
            ],
        ].copy()

    @staticmethod
    def _numeric_series(df: pd.DataFrame, column: str, default: float) -> pd.Series:
        if column in df.columns:
            raw = df[column]
        else:
            raw = pd.Series(default, index=df.index)
        return pd.to_numeric(raw, errors="coerce")

    def _ensure_feature_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        required_feature_cols = set(self.FEATURE_COLUMNS)
        if not required_feature_cols.issubset(df.columns):
            feature_df = self.build_market_features(df)
            drop_cols = [col for col in required_feature_cols if col in df.columns]
            if drop_cols:
                df = df.drop(columns=drop_cols)
            df = df.merge(feature_df, on=["trade_date", "stock_code"], how="left", sort=False)
        df["cross_section_score"] = pd.to_numeric(df["cross_section_score"], errors="coerce").fillna(-1e9).astype(float)
        return df

    def _ensure_single_stock_rank_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        rank_count = self._numeric_series(df, "cross_section_rank_count", 1.0).fillna(1.0).clip(lower=1.0)
        market_rank = self._numeric_series(df, "cross_section_rank", 1.0).fillna(rank_count + 1.0)
        if "cross_section_rank" not in df.columns:
            df["cross_section_rank"] = market_rank
        if "cross_section_rank_count" not in df.columns:
            df["cross_section_rank_count"] = rank_count
        if "cross_section_pct_rank" not in df.columns:
            df["cross_section_pct_rank"] = (market_rank / rank_count).clip(lower=0.0, upper=1.0)
        return df

    def _attach_panel_rank_columns(self, panel: pd.DataFrame) -> pd.DataFrame:
        out = panel.copy()
        out[COL_TRADE_DATE] = pd.to_datetime(out[COL_TRADE_DATE], errors="raise").dt.normalize()
        out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip().str.upper()
        out["cross_section_score"] = pd.to_numeric(out["cross_section_score"], errors="coerce").fillna(-1e9).astype(float)

        drop_cols = [col for col in self.RANK_COLUMNS if col in out.columns]
        if drop_cols:
            out = out.drop(columns=drop_cols)

        rank_source = out.loc[:, [COL_TRADE_DATE, COL_STOCK_CODE, "cross_section_score"]].copy()
        rank_source = rank_source.sort_values(
            [COL_TRADE_DATE, "cross_section_score", COL_STOCK_CODE],
            ascending=[True, False, True],
            kind="mergesort",
        ).reset_index(drop=True)
        grouped = rank_source.groupby(COL_TRADE_DATE, sort=False)
        counts = grouped[COL_STOCK_CODE].transform("size").astype("int64")
        ranks = grouped.cumcount().astype("int64") + 1
        rank_source["cross_section_rank"] = ranks
        rank_source["cross_section_rank_count"] = counts
        rank_source["cross_section_pct_rank"] = ranks.astype("float64") / counts.astype("float64")

        out["__row_order__"] = range(len(out))
        out = out.merge(
            rank_source.loc[:, [COL_TRADE_DATE, COL_STOCK_CODE, *self.RANK_COLUMNS]],
            on=[COL_TRADE_DATE, COL_STOCK_CODE],
            how="left",
            sort=False,
        )
        out = out.sort_values("__row_order__", kind="mergesort").reset_index(drop=True)
        return out.drop(columns=["__row_order__"])

    def _signal_conditions(self, df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
        rank_count = self._numeric_series(df, "cross_section_rank_count", 1.0).fillna(1.0).clip(lower=1.0)
        market_rank = self._numeric_series(df, "cross_section_rank", 1.0).fillna(rank_count + 1.0)
        buy_rank_cutoff = (rank_count * 0.15).clip(lower=1.0)
        hold_rank_cutoff = (rank_count * 0.35).clip(lower=1.0)

        top_rank = market_rank <= buy_rank_cutoff
        still_competitive = market_rank <= hold_rank_cutoff
        trend_ok = (df["close"] > df["ma_20"]) & (df["ma_20"] > df["ma_60"])
        momentum_ok = df["mom_20"] > 0.02
        liquidity_ok = df["volume_ratio_20"] > 0.80

        buy_cond = top_rank & trend_ok & momentum_ok & liquidity_ok
        sell_cond = (~still_competitive) | (df["close"] < df["ma_20"]) | (df["mom_20"] < -0.05) | (df["ma_20"] < df["ma_60"])
        return buy_cond.fillna(False), sell_cond.fillna(False)

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        df = self._ensure_feature_columns(df)
        df = self._ensure_single_stock_rank_columns(df)
        buy_cond, sell_cond = self._signal_conditions(df)

        df = finalize_signals(df, buy_cond, sell_cond)
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df

    @staticmethod
    def _finalize_panel_signals(out: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series) -> pd.DataFrame:
        buy_raw = pd.Series(buy_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
        sell_raw = pd.Series(sell_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
        out[SIGNAL_COL_BUY_RAW] = buy_raw
        out[SIGNAL_COL_SELL_RAW] = sell_raw
        out[SIGNAL_COL_BUY] = buy_raw
        out[SIGNAL_COL_SELL] = sell_raw
        direction_arr = np.full(len(out), DIRECTION_NONE, dtype=object)
        direction_arr[buy_raw] = DIRECTION_BUY
        direction_arr[sell_raw] = DIRECTION_SELL
        out[SIGNAL_COL_DIRECTION] = direction_arr
        return out

    def build_panel_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
        if not set(self.FEATURE_COLUMNS).issubset(panel.columns):
            out = self.build_panel_features(panel)
        else:
            out = panel.sort_values([COL_STOCK_CODE, COL_TRADE_DATE], kind="mergesort").reset_index(drop=True).copy()
        out = self._ensure_feature_columns(out)
        out = self._attach_panel_rank_columns(out)
        buy_cond, sell_cond = self._signal_conditions(out)
        out = self._finalize_panel_signals(out, buy_cond, sell_cond)

        validate_sort_spec_columns(out, self.STRATEGY_META.get("sort_spec"))
        keep_cols = [
            COL_TRADE_DATE,
            COL_STOCK_CODE,
            "open",
            "high",
            "low",
            "close",
            "volume",
            *self.FEATURE_COLUMNS,
            *self.RANK_COLUMNS,
            SIGNAL_COL_BUY_RAW,
            SIGNAL_COL_SELL_RAW,
            SIGNAL_COL_BUY,
            SIGNAL_COL_SELL,
            SIGNAL_COL_DIRECTION,
        ]
        if "stock_name" in out.columns:
            keep_cols.insert(2, "stock_name")
        return out.loc[:, [col for col in keep_cols if col in out.columns]].copy()
