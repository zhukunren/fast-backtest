from __future__ import annotations

from data.timing_readers import (
    create_board_member_cache,
    get_all_board_codes,
    get_board_members,
    read_board_index_for_timing,
    read_index_for_timing,
)

from copy import deepcopy
from typing import Callable

import numpy as np
import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from core.market_timing import (
    apply_timing_filter,
    align_timing_signal,
)
from strategies.templates.guardrails import apply_guardrails

IndicatorBlock = Callable[[pd.DataFrame], None]
ScoreBlock = Callable[[pd.DataFrame], None]
ConditionBlock = Callable[[pd.DataFrame], tuple[pd.Series, pd.Series]]

DEFAULT_RISK_CONTROL = {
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
}


def make_strategy_meta(
    *,
    sort_spec: list[str] | None = None,
    use_index_timing: bool = False,
    use_board_timing: bool = False,
    board_index_codes: list[str] | None = None,
    require_board_member: bool = False,
    portfolio_num_j: int = 5,
    portfolio_num_i: int = 2,
    risk_control: dict | None = None,
) -> dict:
    merged_risk = deepcopy(DEFAULT_RISK_CONTROL)
    if risk_control:
        merged_risk.update(risk_control)
    return {
        "sort_spec": sort_spec or ["-score"],
        "use_index_timing": bool(use_index_timing),
        "use_board_timing": bool(use_board_timing),
        "board_index_codes": list(board_index_codes or []),
        "require_board_member": bool(require_board_member),
        "portfolio_num_j": int(portfolio_num_j),
        "portfolio_num_i": int(portfolio_num_i),
        "risk_control": merged_risk,
    }


def finalize_score(df: pd.DataFrame, raw_score: pd.Series, column: str = "score") -> None:
    df[column] = (
        pd.to_numeric(raw_score, errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .fillna(-1e9)
        .astype(float)
    )


def build_time_ok_factory(
    *,
    index_code: str = "000001.SH",
    style: str = "ma_cross",
    fast: int = 5,
    slow: int = 60,
    breakout_window: int = 20,
    momentum_short: int = 10,
    momentum_long: int = 20,
    slope_lag: int = 5,
    band_window: int = 20,
    volatility_window: int = 20,
    volatility_cap: float = 0.04,
) -> Callable[[str], pd.DataFrame]:
    def build_time_ok(stock_code: str) -> pd.DataFrame:
        from config import get_config
        from data import compute_trade_date_offset

        cfg = get_config()
        start_date = str(cfg.backtest.start_time)
        end_date = str(cfg.backtest.end_time)
        offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
        if offset_days > 0:
            start_date, end_date = compute_trade_date_offset(
                start_date,
                end_date,
                offset_days,
                exchange=cfg.tushare.exchange,
                cal_start=cfg.tushare.trade_cal_start,
                cal_end=cfg.tushare.trade_cal_end,
                allow_clamp=True,
                stock_code=stock_code,
                cfg=cfg,
            )

        index_df = read_index_for_timing(
            str(index_code).strip().upper(),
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
        index_df["high"] = pd.to_numeric(index_df["high"], errors="coerce")
        index_df["low"] = pd.to_numeric(index_df["low"], errors="coerce")

        if style == "ma_cross":
            ma_fast = index_df["close"].rolling(fast, min_periods=fast).mean()
            ma_slow = index_df["close"].rolling(slow, min_periods=slow).mean()
            signal = ma_fast > ma_slow
        elif style == "dual_momentum":
            ret_s = index_df["close"].pct_change(momentum_short)
            ret_l = index_df["close"].pct_change(momentum_long)
            signal = (ret_s > 0) & (ret_l > 0)
        elif style == "ma_slope":
            ma_base = index_df["close"].rolling(slow, min_periods=slow).mean()
            signal = (index_df["close"] > ma_base) & (ma_base > ma_base.shift(slope_lag))
        elif style == "donchian":
            upper = index_df["close"].rolling(breakout_window, min_periods=breakout_window).max()
            signal = index_df["close"] >= upper
        elif style == "band_persistence":
            ma_mid = index_df["close"].rolling(band_window, min_periods=band_window).mean()
            std = index_df["close"].rolling(band_window, min_periods=band_window).std()
            upper = ma_mid + 1.5 * std
            signal = (index_df["close"] > ma_mid) & (index_df["close"] > upper.shift(1))
        elif style == "low_vol_uptrend":
            ma_mid = index_df["close"].rolling(slow, min_periods=slow).mean()
            vol = index_df["close"].pct_change().rolling(volatility_window, min_periods=volatility_window).std()
            signal = (index_df["close"] > ma_mid) & (vol < volatility_cap)
        else:
            raise ValueError(f"unsupported timing style: {style}")

        index_df["time_ok"] = signal.fillna(False).astype(bool)
        return index_df

    return build_time_ok


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    from config import get_config
    from data import compute_trade_date_offset

    board_code = str(board_code or "").strip()
    if not board_code:
        raise ValueError("board_code 不能为空，请在 STRATEGY_META['board_index_codes'] 配置。")

    cfg = get_config()
    start_date = str(cfg.backtest.start_time)
    end_date = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days > 0:
        start_date, end_date = compute_trade_date_offset(
            start_date,
            end_date,
            offset_days,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=board_code,
            cfg=cfg,
        )

    idx_df = read_board_index_for_timing(
        board_code,
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "open", "high", "low"],
        cfg=cfg,
    )
    if idx_df is None or idx_df.empty:
        raise ValueError(f"板块指数数据为空: {board_code}")

    idx_df = idx_df.copy()
    idx_df["trade_date"] = pd.to_datetime(idx_df["trade_date"], errors="raise").dt.normalize()
    idx_df = idx_df.sort_values("trade_date", kind="mergesort")
    idx_df["close"] = pd.to_numeric(idx_df["close"], errors="raise")
    idx_df["ma5"] = idx_df["close"].rolling(5, min_periods=5).mean()
    idx_df["ma60"] = idx_df["close"].rolling(60, min_periods=60).mean()
    idx_df["board_time_ok"] = (idx_df["ma5"] > idx_df["ma60"]).fillna(False).astype(bool)
    idx_df["time_ok"] = idx_df["board_time_ok"]
    return idx_df[["trade_date", "time_ok", "board_time_ok"]]


def run_template_strategy(
    df: pd.DataFrame,
    *,
    strategy_meta: dict,
    build_time_ok: Callable[[str], pd.DataFrame],
    indicators_block: IndicatorBlock,
    score_block: ScoreBlock,
    conditions_block: ConditionBlock,
) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)

    validate_no_duplicate_dates(df)
    validate_required_columns(df)

    indicators_block(df)
    score_block(df)

    use_index_timing = bool(strategy_meta.get("use_index_timing", False))
    use_board_timing = bool(strategy_meta.get("use_board_timing", False))
    require_board_member = bool(strategy_meta.get("require_board_member", False))
    apply_now = False

    raw_board = strategy_meta.get("board_index_codes", strategy_meta.get("board_index_code", ""))
    if isinstance(raw_board, str):
        board_codes = [s.strip() for s in raw_board.split(",") if s.strip()]
    elif isinstance(raw_board, (list, tuple)):
        board_codes = [str(s).strip() for s in raw_board if str(s).strip()]
    else:
        board_codes = []
    board_codes = list(dict.fromkeys(board_codes))

    if not board_codes and (use_board_timing or require_board_member):
        board_codes = list(get_all_board_codes(cache=create_board_member_cache()))

    _ = apply_timing_filter(
        df,
        build_time_ok=build_time_ok,
        use_index_timing=use_index_timing,
        apply_filter=apply_now,
    )

    if apply_now and board_codes:
        board_member_ok = pd.Series(False, index=df.index)
        board_time_ok = pd.Series(False, index=df.index)
        for code in board_codes:
            members = get_board_members(code, cache=create_board_member_cache())
            if require_board_member:
                member_mask = df["stock_code"].astype(str).str.upper().isin(members)
            else:
                member_mask = pd.Series(True, index=df.index)

            if use_board_timing:
                board_df = build_board_time_ok(code)
                idx_series = pd.Series(
                    board_df["board_time_ok"].astype(bool).to_numpy(),
                    index=board_df["trade_date"],
                )
                time_mask = align_timing_signal(idx_series, df)
            else:
                time_mask = pd.Series(True, index=df.index)

            board_member_ok |= member_mask
            board_time_ok |= time_mask

        df["board_member_ok"] = board_member_ok
        df["board_time_ok"] = board_time_ok

    buy_cond, sell_cond = conditions_block(df)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    return apply_guardrails(df, buy_cond, sell_cond, strategy_meta["sort_spec"])
