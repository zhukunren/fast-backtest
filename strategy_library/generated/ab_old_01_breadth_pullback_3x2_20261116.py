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
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "use_market_features": True,
    "market_rank_specs": [],
    "market_aggregate_specs": [
        {"source_col": "mf_above20", "output_col": "market_trend", "agg": "mean"},
        {"source_col": "mf_up", "output_col": "market_up", "agg": "mean"},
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
        "enable_dd": True,
        "warn_dd": -0.06,
        "danger_dd": -0.1,
        "lock_dd": -0.14,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.99,
        "dd_ratio_danger": 0.93,
        "dd_ratio_lock": 0.82,
    },
    "name": "production_ab_01",
}
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "ab_old_01_breadth_pullback_3x2_20261116",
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
        "enable_dd": True,
        "warn_dd": -0.06,
        "danger_dd": -0.1,
        "lock_dd": -0.14,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.99,
        "dd_ratio_danger": 0.93,
        "dd_ratio_lock": 0.82,
    },
}


def _add_shared_indicators(df: pd.DataFrame) -> pd.DataFrame:
    close = pd.to_numeric(df["close"], errors="coerce")
    df["ma5"] = close.rolling(5, min_periods=5).mean()
    df["ma20"] = close.rolling(20, min_periods=20).mean()
    df["ma60"] = close.rolling(60, min_periods=60).mean()
    df["ret1"] = close.pct_change(1, fill_method=None)
    df["ret3"] = close.pct_change(3, fill_method=None)
    df["ret20"] = close.pct_change(20, fill_method=None)
    df["amount20"] = pd.to_numeric(df["amount"], errors="coerce").rolling(20, min_periods=20).mean()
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
    df["mf_above20"] = (df["close"] > df["ma20"]).where(df["ma20"].notna()).astype(float)
    df["mf_up"] = (df["ret1"] > 0).where(df["ret1"].notna()).astype(float)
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
    df["distance20"] = df["close"] / df["ma20"] - 1.0
    df["score"] = df["amount20"].replace([np.inf, -np.inf], np.nan).fillna(-1e30).astype(float)
    liquidity_ok = (df["volume"] > 0) & (df["amount20"] > 10000)
    enough_history = df["ma60"].notna()
    market_ok = (df["market_trend"] > 0.5) | (df["market_up"] > 0.6)
    pullback = df["ret3"].between(-0.25, -0.06)
    buy_cond = liquidity_ok & enough_history & market_ok & pullback
    sell_cond = (df["close"] > df["ma5"]) | (df["market_trend"] < 0.15)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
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
