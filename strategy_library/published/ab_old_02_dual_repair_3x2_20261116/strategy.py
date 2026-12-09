from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, SignalBatch, compute_feature_batch


def normalize_columns(frame):
    return frame


def parse_trade_date(frame):
    return frame


def validate_no_duplicate_dates(frame):
    assert not frame[["stock_code", "trade_date"]].duplicated().any()


def validate_required_columns(frame):
    assert {"stock_code", "trade_date", "open", "high", "low", "close", "volume", "amount"} <= set(frame)


def capture_raw_intent(frame, buy, sell, *args, **kwargs):
    out = frame.copy()
    out["bridge_buy"] = np.asarray(buy, dtype=bool)
    out["bridge_sell"] = np.asarray(sell, dtype=bool)
    return out


HISTORICAL_META = {
    "sort_spec": ["-score"],
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {"source_col": "mf_above20", "output_col": "market_trend_breadth", "agg": "mean"},
        {"source_col": "mf_daily_return", "output_col": "market_daily_median", "agg": "median"},
        {"source_col": "mf_breadth_gain5", "output_col": "market_breadth_gain5", "agg": "mean"},
        {"source_col": "mf_market_return200", "output_col": "market_long_momentum", "agg": "median"},
    ],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "enable_dd": False,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
    "name": "production_ab_01",
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
}
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "ab_old_02_dual_repair_3x2_20261116",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "risk_control": {
        "enable_nv": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "enable_dd": False,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
}


def _add_shared_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values("trade_date", kind="mergesort")
    c = pd.to_numeric(df["close"], errors="coerce")
    df["ret_1"] = c.pct_change(1, fill_method=None)
    df["ret_3"] = c.pct_change(3, fill_method=None)
    df["vol_20"] = df["ret_1"].rolling(20, min_periods=20).std()
    df["mom_20"] = c.pct_change(20, fill_method=None)
    df["mom_60"] = c.pct_change(60, fill_method=None)
    df["ma_20"] = c.rolling(20, min_periods=20).mean()
    df["ma_60"] = c.rolling(60, min_periods=60).mean()
    df["volume_ratio"] = df["volume"] / df["volume"].rolling(20, min_periods=20).mean()
    df["close_location"] = (c - df["low"]) / (df["high"] - df["low"]).replace(0, np.nan)
    return df


def legacy_market_sources(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
    validate_required_columns(df)
    rank_specs = HISTORICAL_META.get("market_rank_specs", []) or []
    feature_cols = [
        str(item.get("feature_col", "")).strip()
        for item in rank_specs
        if isinstance(item, dict) and str(item.get("feature_col", "")).strip()
    ]
    feature_cols = list(dict.fromkeys(feature_cols))
    aggregate_specs = HISTORICAL_META.get("market_aggregate_specs", []) or []
    aggregate_source_cols = [
        str(item.get("source_col", "")).strip()
        for item in aggregate_specs
        if isinstance(item, dict) and str(item.get("source_col", "")).strip()
    ]
    aggregate_source_cols = list(dict.fromkeys(aggregate_source_cols))
    df = _add_shared_indicators(df)
    above20 = (df["close"] > df["ma_20"]).where(df["ma_20"].notna(), np.nan).astype(float)
    df["mf_above20"] = above20
    df["mf_daily_return"] = df["ret_1"].astype(float)
    df["mf_breadth_gain5"] = above20 - above20.shift(5)
    df["mf_market_return200"] = df["close"].pct_change(200, fill_method=None)
    raw_passthrough = HISTORICAL_META.get("market_feature_passthrough_cols", [])
    if isinstance(raw_passthrough, str):
        passthrough_cols = [col.strip() for col in raw_passthrough.split(",") if col.strip()]
    elif isinstance(raw_passthrough, (list, tuple)):
        passthrough_cols = [str(col).strip() for col in raw_passthrough if col is not None and str(col).strip()]
    else:
        passthrough_cols = []
    return_cols = ["trade_date", "stock_code"]
    return_cols.extend((col for col in feature_cols if col not in return_cols))
    return_cols.extend((col for col in aggregate_source_cols if col not in return_cols))
    return_cols.extend((col for col in passthrough_cols if col not in return_cols))
    missing_cols = [col for col in return_cols if col not in df.columns]
    if missing_cols:
        raise ValueError(
            f"legacy_market_sources missing declared columns: {missing_cols}; check market_rank_specs/market_aggregate_specs/market_feature_passthrough_cols"
        )
    return df.loc[:, return_cols].copy()


def legacy_trade_rules(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(df)
    validate_required_columns(df)
    df = _add_shared_indicators(df)
    df["amount_daily"] = pd.to_numeric(df["amount"], errors="coerce")
    df["score"] = df["mom_60"].replace([np.inf, -np.inf], np.nan).fillna(-1000000000.0).astype(float)
    buy_cond = (
        (
            (df["market_daily_median"] > 0.02)
            | (df["market_trend_breadth"] < 0.15) & (df["market_daily_median"] > 0.005)
            | (df["market_daily_median"] > 0.01) & (df["market_breadth_gain5"] > 0.15)
        )
        & (df["amount_daily"] > 30000.0)
        & (df["volume"] > 0)
        & df["ma_60"].notna()
        & (df["mom_60"] > 0.0)
        & (df["volume_ratio"] > 0.0)
        & ((df["mom_20"] < -0.1) & (df["ret_1"] > 0.025) & (df["ret_1"] < 0.15) & (df["close_location"] > 0.65))
    )
    bull_candidate = (
        (df["market_long_momentum"] > 0.0)
        & (df["market_trend_breadth"] > 0.5)
        & (df["market_daily_median"] > 0.0)
        & (df["close"] > df["ma_20"])
        & (df["mom_60"] > 0.2)
        & (df["mom_60"] < 1.0)
        & (df["mom_20"] > 0.0)
        & (df["ret_3"] < 0.0)
        & (df["ret_1"] > 0.01)
        & (df["ret_1"] < 0.12)
        & (df["vol_20"] < 0.03)
        & (df["close_location"] > 0.65)
        & (df["amount_daily"] > 30000.0)
        & (df["volume"] > 0.0)
    ).fillna(False)
    buy_cond = buy_cond | bull_candidate
    buy_cond = buy_cond.fillna(False)
    recent_entry = buy_cond.astype(float).rolling(6, min_periods=1).max()
    sell_cond = ((recent_entry < 0.5) | (df["market_daily_median"] < -0.02)).fillna(False)
    df = capture_raw_intent(df, buy_cond, sell_cond, HISTORICAL_META["sort_spec"])
    return df


def replay_features(frame):
    source_parts = []
    for _, part in frame.groupby("stock_code", sort=False):
        out = legacy_market_sources(part.copy())
        pd.testing.assert_frame_equal(
            out[["stock_code", "trade_date"]].reset_index(drop=True),
            part[["stock_code", "trade_date"]].reset_index(drop=True),
        )
        out.index = part.index
        source_parts.append(out)
    market = pd.concat(source_parts).sort_index()
    aggregate = {}
    for spec in HISTORICAL_META["market_aggregate_specs"]:
        aggregate[spec["output_col"]] = market.groupby("trade_date", sort=False)[spec["source_col"]].agg(spec["agg"])
    results = []
    for _, part in frame.groupby("stock_code", sort=False):
        work = part.copy()
        for name, values in aggregate.items():
            work[name] = work["trade_date"].map(values)
        out = legacy_trade_rules(work)
        for col in frame.columns:
            pd.testing.assert_series_equal(
                out[col].reset_index(drop=True), part[col].reset_index(drop=True), check_dtype=False
            )
        out.index = part.index
        out["bridge_priority"] = out.pop("score")
        results.append(out)
    return pd.concat(results).sort_index()


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel):
        return compute_feature_batch(panel, replay_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel):
        return SignalBatch(
            buy_raw=np.asarray(panel.column("bridge_buy"), dtype=bool).copy(),
            sell_raw=np.asarray(panel.column("bridge_sell"), dtype=bool).copy(),
            columns={"score": np.asarray(panel.column("bridge_priority"), dtype=float).copy()},
        )
