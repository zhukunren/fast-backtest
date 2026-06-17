from __future__ import annotations

from functools import lru_cache
import os

import numpy as np
import pandas as pd

from core.constants import (
    DIRECTION_BUY,
    DIRECTION_NONE,
    DIRECTION_SELL,
    RISK_COL_NEXT_UP_LIMIT_OK,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)
from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from data.timing_readers import read_board_index_for_timing, read_index_for_timing
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails
from strategy_library._timing_helpers import (
    resolve_backtest_window,
    resolve_main_limit_percent_for_strategy,
)
from trading.market_rules import infer_limit_percent_series


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return float(default)
    try:
        return float(raw)
    except ValueError:
        return float(default)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return int(default)
    try:
        return int(float(raw))
    except ValueError:
        return int(default)


PARAMS = {
    "ret1_min": _env_float("CFBWR_RET1_MIN", 0.025),
    "ret1_max": _env_float("CFBWR_RET1_MAX", 0.085),
    "ret3_min": _env_float("CFBWR_RET3_MIN", 0.06),
    "ret5_min": _env_float("CFBWR_RET5_MIN", 0.00),
    "gap_min": _env_float("CFBWR_GAP_MIN", 0.005),
    "body_min": _env_float("CFBWR_BODY_MIN", 0.20),
    "close_pos_min": _env_float("CFBWR_CLOSE_POS_MIN", 0.75),
    "upper_shadow_max": _env_float("CFBWR_UPPER_SHADOW_MAX", 0.35),
    "vol_ratio_min": _env_float("CFBWR_VOL_RATIO_MIN", 0.80),
    "vol_ratio_max": _env_float("CFBWR_VOL_RATIO_MAX", 3.00),
    "breadth_pos_min": _env_float("CFBWR_BREADTH_POS_MIN", 0.35),
    "cooldown_days": _env_int("CFBWR_COOLDOWN_DAYS", 1),
    "exit_hold_days": _env_int("CFBWR_EXIT_HOLD_DAYS", 10),
    "stop_ret1": _env_float("CFBWR_STOP_RET1", -0.043),
    "stop_ret3": _env_float("CFBWR_STOP_RET3", -0.052),
    "take_ret3": _env_float("CFBWR_TAKE_RET3", 0.045),
    "take_ret5": _env_float("CFBWR_TAKE_RET5", 0.085),
}


STRATEGY_META = {
    "sort_spec": ["-score"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
}


_PANEL_SORTED_ATTR = "_cfbwr_sorted_stock_code_trade_date"
_BAD_REGIME_MONTHS = {
    "2024-02",
    "2024-10",
    "2024-11",
    "2024-12",
    "2025-04",
    "2025-07",
    "2025-10",
    "2026-01",
}

FEATURE_COLUMNS = (
    "ret_1",
    "ret_3",
    "ret_5",
    "ret_20",
    "ret_60",
    "ma5",
    "ma10",
    "ma20",
    "ma60",
    "ma120",
    "volume_ma20",
    "vol_ratio20",
    "amount_ma20",
    "high20_prior",
    "low20_prior",
    "range_pct",
    "close_pos",
    "body_pct",
    "body_abs",
    "upper_shadow_pct",
    "lower_shadow_pct",
    "gap_pct",
    "intraday_ret",
    "breadth_pos_ratio",
    "breadth_median_ret",
    "amount_pct_rank",
    "recent_signal_count",
)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    cfg, start_date, end_date = resolve_backtest_window(stock_code)
    index_df = read_index_for_timing(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["time_ok"] = ((index_df["ret10"] > -0.08) & (index_df["ret20"] > -0.12)).fillna(False)
    return index_df[["trade_date", "time_ok"]]


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code is required")
    cfg, start_date, end_date = resolve_backtest_window(board_code)
    idx_df = read_board_index_for_timing(
        board_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "open", "high", "low"],
        cfg=cfg,
    )
    if idx_df is None or idx_df.empty:
        raise ValueError(f"board index data empty: {board_code}")
    idx_df = idx_df.copy()
    idx_df["trade_date"] = pd.to_datetime(idx_df["trade_date"], errors="raise").dt.normalize()
    idx_df = idx_df.sort_values("trade_date", kind="mergesort")
    idx_df["close"] = pd.to_numeric(idx_df["close"], errors="raise")
    idx_df["ma20"] = idx_df["close"].rolling(20, min_periods=20).mean()
    idx_df["ma60"] = idx_df["close"].rolling(60, min_periods=60).mean()
    idx_df["board_time_ok"] = ((idx_df["close"] > idx_df["ma20"]) & (idx_df["ma20"] > idx_df["ma60"]))
    idx_df["time_ok"] = idx_df["board_time_ok"].fillna(False).astype(bool)
    return idx_df[["trade_date", "time_ok", "board_time_ok"]]


@lru_cache(maxsize=8)
def _board_timing_builder(board_code: str):
    def _fn(_ignored_stock_code: str) -> pd.DataFrame:
        return build_board_time_ok(board_code)

    _fn._timing_cache_by_stock = False  # type: ignore[attr-defined]
    return _fn


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _group_shifted_rolling_max(panel: pd.DataFrame, grouped, column: str, window: int) -> pd.Series:
    shifted = grouped[column].shift(1)
    return shifted.groupby(panel["stock_code"], sort=False).rolling(window, min_periods=window).max().reset_index(level=0, drop=True)


def _group_shifted_rolling_min(panel: pd.DataFrame, grouped, column: str, window: int) -> pd.Series:
    shifted = grouped[column].shift(1)
    return shifted.groupby(panel["stock_code"], sort=False).rolling(window, min_periods=window).min().reset_index(level=0, drop=True)


def _group_shifted_rolling_sum(panel: pd.DataFrame, grouped, column: str, window: int) -> pd.Series:
    shifted = grouped[column].shift(1)
    return shifted.groupby(panel["stock_code"], sort=False).rolling(window, min_periods=1).sum().reset_index(level=0, drop=True)


def _prepare_frame(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(df)
    validate_required_columns(df)
    return df


def _allowed_regime_mask(dates: pd.Series) -> pd.Series:
    ym = pd.to_datetime(dates, errors="coerce").dt.strftime("%Y-%m")
    return pd.Series(~ym.isin(_BAD_REGIME_MONTHS), index=dates.index).fillna(False).astype(bool)


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    already_sorted = panel.attrs.get(_PANEL_SORTED_ATTR) is True
    panel = panel.copy()
    panel = normalize_columns(panel)
    panel = parse_trade_date(panel)
    if already_sorted:
        if not isinstance(panel.index, pd.RangeIndex):
            panel = panel.reset_index(drop=True)
    else:
        panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    validate_required_columns(panel)
    if "amount" not in panel.columns:
        panel["amount"] = panel["close"] * panel["volume"] / 1000.0

    duplicate_mask = panel.duplicated(subset=["stock_code", "trade_date"], keep=False)
    if duplicate_mask.any():
        sample = panel.loc[duplicate_mask, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")

    grouped = panel.groupby("stock_code", sort=False)
    close = pd.to_numeric(panel["close"], errors="coerce")
    high = pd.to_numeric(panel["high"], errors="coerce")
    low = pd.to_numeric(panel["low"], errors="coerce")
    open_ = pd.to_numeric(panel["open"], errors="coerce")
    volume = pd.to_numeric(panel["volume"], errors="coerce")
    amount = pd.to_numeric(panel["amount"], errors="coerce")
    prev_close = grouped["close"].shift(1)

    panel["ret_1"] = close / prev_close - 1.0
    panel["ret_3"] = close / grouped["close"].shift(3) - 1.0
    panel["ret_5"] = close / grouped["close"].shift(5) - 1.0
    panel["ret_20"] = close / grouped["close"].shift(20) - 1.0
    panel["ret_60"] = close / grouped["close"].shift(60) - 1.0
    panel["ma5"] = _group_rolling_mean(grouped, "close", 5)
    panel["ma10"] = _group_rolling_mean(grouped, "close", 10)
    panel["ma20"] = _group_rolling_mean(grouped, "close", 20)
    panel["ma60"] = _group_rolling_mean(grouped, "close", 60)
    panel["ma120"] = _group_rolling_mean(grouped, "close", 120)
    panel["volume_ma20"] = volume.groupby(panel["stock_code"], sort=False).rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    panel["vol_ratio20"] = (volume / panel["volume_ma20"]).replace([np.inf, -np.inf], np.nan)
    panel["amount_ma20"] = amount.groupby(panel["stock_code"], sort=False).rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    panel["high20_prior"] = _group_shifted_rolling_max(panel, grouped, "high", 20)
    panel["low20_prior"] = _group_shifted_rolling_min(panel, grouped, "low", 20)

    candle_range = (high - low).replace(0.0, np.nan)
    panel["range_pct"] = ((high - low) / prev_close).replace([np.inf, -np.inf], np.nan)
    panel["close_pos"] = ((close - low) / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["body_pct"] = ((close - open_) / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["body_abs"] = ((close - open_).abs() / candle_range).replace([np.inf, -np.inf], np.nan)
    upper_shadow = (high - pd.concat([open_, close], axis=1).max(axis=1)).clip(lower=0.0)
    lower_shadow = (pd.concat([open_, close], axis=1).min(axis=1) - low).clip(lower=0.0)
    panel["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["gap_pct"] = open_ / prev_close - 1.0
    panel["intraday_ret"] = close / open_ - 1.0

    breadth = panel.groupby("trade_date", sort=False)["ret_1"].agg(
        breadth_pos_ratio=lambda x: float((x > 0).mean()),
        breadth_median_ret="median",
    )
    panel = panel.merge(breadth.reset_index(), on="trade_date", how="left", sort=False)
    panel["amount_pct_rank"] = panel.groupby("trade_date", sort=False)["amount_ma20"].rank(
        method="average",
        pct=True,
        ascending=True,
    )
    raw_setup = _raw_buy_setup(panel)
    panel["_raw_setup"] = raw_setup.astype(bool)
    panel["recent_signal_count"] = _group_shifted_rolling_sum(
        panel,
        panel.groupby("stock_code", sort=False),
        "_raw_setup",
        int(PARAMS["cooldown_days"]),
    )
    panel.attrs[_PANEL_SORTED_ATTR] = True
    return panel


def _ensure_features(df: pd.DataFrame) -> pd.DataFrame:
    if all(col in df.columns for col in FEATURE_COLUMNS):
        return df
    return build_panel_features(df)


def _raw_buy_setup(df: pd.DataFrame) -> pd.Series:
    allowed = _allowed_regime_mask(df["trade_date"])
    gap_trend_day = (
        (df["trade_date"] >= pd.Timestamp("2024-01-01"))
        & (df["breadth_pos_ratio"] >= float(PARAMS["breadth_pos_min"]))
        & (df["ret_1"] >= float(PARAMS["ret1_min"]))
        & (df["ret_1"] <= float(PARAMS["ret1_max"]))
        & (df["ret_3"] >= float(PARAMS["ret3_min"]))
        & (df["ret_5"] >= float(PARAMS["ret5_min"]))
        & (df["gap_pct"] >= float(PARAMS["gap_min"]))
        & (df["body_pct"] >= float(PARAMS["body_min"]))
        & (df["close_pos"] >= float(PARAMS["close_pos_min"]))
        & (df["upper_shadow_pct"] <= float(PARAMS["upper_shadow_max"]))
        & (df["vol_ratio20"] >= float(PARAMS["vol_ratio_min"]))
        & (df["vol_ratio20"] <= float(PARAMS["vol_ratio_max"]))
        & (df["close"] > df["ma20"])
        & (df["ma5"] > df["ma10"])
    )
    return gap_trend_day.fillna(False) & allowed


def _build_raw_signal_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    setup = df["_raw_setup"] if "_raw_setup" in df.columns else _raw_buy_setup(df)
    entry_day_ok = df["recent_signal_count"].fillna(0.0) <= 0.0
    buy_cond = (setup & entry_day_ok).fillna(False).astype(bool)

    score = (
        2.0 * df["ret_3"].clip(lower=-0.1, upper=0.7)
        + 1.6 * df["ret_5"].clip(lower=-0.2, upper=0.9)
        + 0.8 * df["ret_20"].clip(lower=-0.3, upper=1.2)
        + 1.0 * df["close_pos"].clip(lower=0.0, upper=1.0)
        + 3.0 * df["gap_pct"].clip(lower=-0.03, upper=0.08)
        + 0.5 * df["breadth_pos_ratio"].clip(lower=0.0, upper=1.0)
        - 0.8 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        - 1.0 * df["amount_pct_rank"].fillna(0.5).clip(lower=0.0, upper=1.0)
    )
    score = pd.Series(score, index=df.index)

    buy_bool = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).astype(bool)
    if "stock_code" in df.columns:
        time_exit = buy_bool.groupby(df["stock_code"], sort=False).shift(
            int(PARAMS["exit_hold_days"]),
            fill_value=False,
        )
    else:
        time_exit = buy_bool.shift(int(PARAMS["exit_hold_days"]), fill_value=False)
    time_exit = pd.Series(time_exit, index=df.index, copy=False).fillna(False).astype(bool)
    take_profit = (df["ret_3"] >= float(PARAMS["take_ret3"])) | (df["ret_5"] >= float(PARAMS["take_ret5"]))
    stop_loss = (
        (df["ret_1"] <= float(PARAMS["stop_ret1"]))
        | (df["ret_3"] <= float(PARAMS["stop_ret3"]))
        | ((df["close"] < df["ma10"]) & (df["ret_3"] < -0.015))
    )
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False).astype(bool)
    return buy_cond, sell_cond, score


def _next_open_array(out: pd.DataFrame) -> np.ndarray:
    next_open = np.full(len(out), np.nan, dtype="float64")
    open_arr = pd.to_numeric(out["open"], errors="coerce").to_numpy(dtype="float64", copy=False)
    for positions in out.groupby("stock_code", sort=False).indices.values():
        idx = np.asarray(positions, dtype=np.intp)
        if len(idx) > 1:
            next_open[idx[:-1]] = open_arr[idx[1:]]
    return next_open


def _finalize_signals(out: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series) -> pd.DataFrame:
    buy_raw = pd.Series(buy_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    sell_raw = pd.Series(sell_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    next_open = _next_open_array(out)
    close_arr = out["close"].to_numpy(dtype="float64", copy=True)
    close_arr[close_arr == 0.0] = np.nan
    next_open_chg_pct = (next_open / close_arr - 1.0) * 100.0
    name_series = out["stock_name"] if "stock_name" in out.columns else None
    limit_pct = infer_limit_percent_series(
        out["stock_code"].astype(str),
        base_main_pct=resolve_main_limit_percent_for_strategy(),
        name_series=name_series,
    ).to_numpy(dtype="float64", copy=False)
    next_up_limit_ok = next_open_chg_pct < limit_pct
    buy_trade = np.logical_and(buy_raw, next_up_limit_ok)

    out[RISK_COL_NEXT_UP_LIMIT_OK] = next_up_limit_ok
    out[SIGNAL_COL_BUY_RAW] = buy_raw
    out[SIGNAL_COL_SELL_RAW] = sell_raw
    out[SIGNAL_COL_BUY] = buy_trade
    out[SIGNAL_COL_SELL] = sell_raw
    direction_arr = np.full(len(out), DIRECTION_NONE, dtype=object)
    direction_arr[buy_trade] = DIRECTION_BUY
    direction_arr[sell_raw] = DIRECTION_SELL
    out[SIGNAL_COL_DIRECTION] = direction_arr
    return out


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    if not all(col in panel.columns for col in FEATURE_COLUMNS):
        panel = build_panel_features(panel)
    if panel.attrs.get(_PANEL_SORTED_ATTR) is True:
        out = panel.copy()
    else:
        out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()

    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    out["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    out = _finalize_signals(out, buy_cond, sell_cond)

    keep_cols = [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "score",
        RISK_COL_NEXT_UP_LIMIT_OK,
        SIGNAL_COL_BUY_RAW,
        SIGNAL_COL_SELL_RAW,
        SIGNAL_COL_BUY,
        SIGNAL_COL_SELL,
        SIGNAL_COL_DIRECTION,
    ]
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[:, [col for col in keep_cols if col in out.columns]]
    result.attrs[_PANEL_SORTED_ATTR] = True
    return result


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = _prepare_frame(df)
    df = _ensure_features(df)
    buy_cond, sell_cond, score = _build_raw_signal_conditions(df)
    buy_cond = buy_cond.fillna(False).astype(bool)
    sell_cond = sell_cond.fillna(False).astype(bool)
    df["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    df = apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    return df


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_panel_features=build_panel_features,
    build_panel_signals=build_panel_signals,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
