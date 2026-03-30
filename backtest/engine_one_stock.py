"""
Single-stock backtest pipeline.
"""
from __future__ import annotations

from collections.abc import Mapping
import os
from pathlib import Path
import time
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DEFAULT_TRADE_CALENDAR_MISSING_WARN_RATIO,
    DIRECTION_BUY,
    DIRECTION_SELL,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)
from core.exceptions import ConfigurationError, DataValidationError, PriceDataError, StrategyError
from core.logging import log_info, log_warn
from core.normalizers import is_empty_value
from core.output_utils import is_fast_pipeline, should_write_outputs
from core.schema import SIGNAL_NORMALIZED_ATTR, SIGNAL_SORTED_DATE_CODE_ATTR, normalize_trade_output
from core.strategy_runtime import resolve_strategy, resolve_trade_callable
from core.strategy_spec import StrategySpec
from data import compute_trade_date_offset, get_trade_days_cached, read_ohlcv_from_mysql

from .engine_metrics import backtest_results, build_trades_from_signals
from core.trade_state_machine import apply_trade_state_machine as _apply_trade_state_machine

_EXPECTED_MISSING_DATA_HINTS = (
    "查询结果为空",
    "stock_data 文件不存在",
    "本地行情文件不存在",
    "表不存在",
    "no such table",
)


def _is_expected_missing_data_error(exc: Exception) -> bool:
    if isinstance(exc, (FileNotFoundError, PriceDataError)):
        return True
    msg = str(exc).lower()
    return any(hint.lower() in msg for hint in _EXPECTED_MISSING_DATA_HINTS)


def _is_probable_index_code(stock_code: str) -> bool:
    code = str(stock_code or "").strip().upper()
    if "." not in code:
        return False
    raw, market = code.split(".", 1)
    if len(raw) != 6 or not raw.isdigit():
        return False
    if market == "SH" and raw.startswith("000"):
        return True
    if market == "SZ" and raw.startswith("399"):
        return True
    return False


def _ensure_strategy_ready(
    *,
    strategy=None,
    trade_func=None,
    strategy_module_name: str | None = None,
    cfg=None,
):
    return resolve_strategy(
        strategy=strategy,
        trade_func=trade_func,
        strategy_module_name=strategy_module_name,
        cfg=cfg,
    )


def _canonicalize_raw_signal_cols(df_in: pd.DataFrame) -> pd.DataFrame:
    signal_cols = {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW}
    out_df = df_in
    for col in list(out_df.columns):
        low = str(col).lower()
        if low in signal_cols and col != low:
            if low in out_df.columns:
                out_df = out_df.drop(columns=[col])
            else:
                out_df = out_df.rename(columns={col: low})
    return out_df


def _check_trade_calendar(
    df: pd.DataFrame,
    *,
    stock_code: str,
    start_eval: pd.Timestamp | None,
    end_eval: pd.Timestamp | None,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    cfg,
) -> None:
    if not bool(cfg.run.check_trade_calendar):
        return
    if bool(cfg.run.quiet):
        return
    try:
        if COL_TRADE_DATE not in df.columns:
            raise DataValidationError(f"缺少 {COL_TRADE_DATE} 列")
        df_days = df[COL_TRADE_DATE]
        if not pd.api.types.is_datetime64_any_dtype(df_days):
            df_days = pd.to_datetime(df_days, errors="raise").dt.normalize()
        if df_days.isna().any():
            raise DataValidationError(f"{COL_TRADE_DATE} 存在 NaT")

        check_start = start_eval if start_eval is not None else start_ts
        check_end = end_eval if end_eval is not None else end_ts
        trade_days = get_trade_days_cached(
            check_start.strftime("%Y%m%d"),
            check_end.strftime("%Y%m%d"),
            exchange=cfg.tushare.exchange or "",
            cfg=cfg,
        )
        if trade_days:
            actual_days = set(df_days.tolist())
            missing = [d for d in trade_days if d not in actual_days]
            missing_ratio = len(missing) / len(trade_days)
            warn_ratio = float(cfg.run.trade_calendar_missing_warn_ratio or DEFAULT_TRADE_CALENDAR_MISSING_WARN_RATIO)
            if missing_ratio >= warn_ratio:
                sample = [d.strftime("%Y%m%d") for d in missing[:5]]
                log_info(
                    f"[CALENDAR_GAP] stock={stock_code} expected={len(trade_days)} "
                    f"missing={len(missing)} ratio={missing_ratio:.4f} sample={sample}"
                )
    except Exception as e:
        log_info(f"[CALENDAR_GAP] stock={stock_code} check_failed={e}")


def _collect_warmup_shortfall(
    df: pd.DataFrame,
    *,
    stock_code: str,
    start_eval: pd.Timestamp | None,
    offset_days: int,
) -> dict | None:
    if offset_days <= 0 or COL_TRADE_DATE not in df.columns or start_eval is None:
        return None
    td_series = df[COL_TRADE_DATE]
    if not pd.api.types.is_datetime64_any_dtype(td_series):
        td_series = pd.to_datetime(td_series, errors="raise").dt.normalize()
    if td_series.isna().any():
        bad = df.loc[td_series.isna()].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: {COL_TRADE_DATE} 存在 NaT（示例：{bad}）")
    pre_count = int((td_series < start_eval).sum())
    if pre_count >= offset_days:
        return None
    actual_start = td_series.min()
    actual_end = td_series.max()
    actual_start_str = actual_start.strftime("%Y%m%d") if pd.notna(actual_start) else ""
    actual_end_str = actual_end.strftime("%Y%m%d") if pd.notna(actual_end) else ""
    return {
        "stock_code": stock_code,
        "pre_count": int(pre_count),
        "offset_days": int(offset_days),
        "actual_start": actual_start_str,
        "actual_end": actual_end_str,
    }


def _validate_trade_frame_contract(df: pd.DataFrame, *, stock_code: str) -> pd.DataFrame:
    if df is None or df.empty:
        raise DataValidationError(f"{stock_code}: trade_function 返回空 DataFrame。")

    required_cols = {COL_TRADE_DATE, COL_STOCK_CODE, "open", "high", "low", "close"}
    missing = required_cols - set(df.columns)
    if missing:
        raise DataValidationError(f"{stock_code}: trade_function 输出缺少价格列 {sorted(missing)}。")

    out = df
    td = out[COL_TRADE_DATE]
    if not pd.api.types.is_datetime64_any_dtype(td):
        out = df.copy()
        out[COL_TRADE_DATE] = pd.to_datetime(out[COL_TRADE_DATE], errors="raise").dt.normalize()
        td = out[COL_TRADE_DATE]

    if td.isna().any():
        bad = out.loc[td.isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: trade_date 存在 NaT（示例：{bad}）。")
    if not td.is_monotonic_increasing:
        raise DataValidationError(f"{stock_code}: trade_function 输出必须按 trade_date 升序。")
    if td.duplicated().any():
        dup = out.loc[td.duplicated(), [COL_TRADE_DATE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: trade_date 存在重复（示例：{dup}）。")
    return out


def _attach_signal_payload_industry(
    signal_payload: pd.DataFrame,
    *,
    stock_industry_map: Mapping[str, object] | None = None,
) -> pd.DataFrame:
    if (
        stock_industry_map is None
        or signal_payload.empty
        or "industry" in signal_payload.columns
        or COL_STOCK_CODE not in signal_payload.columns
    ):
        return signal_payload

    stock_codes = signal_payload[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    out = signal_payload.copy()
    out["industry"] = stock_codes.map(stock_industry_map)
    return out


def _build_signal_payload(
    df: pd.DataFrame,
    spec: StrategySpec,
    *,
    stock_industry_map: Mapping[str, object] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    buy_payload_df: pd.DataFrame | None = None
    if {SIGNAL_COL_BUY, SIGNAL_COL_SELL}.issubset(df.columns):
        buy_mask = df[SIGNAL_COL_BUY].fillna(False).to_numpy(dtype=bool)
        sell_mask = df[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool)
        signal_mask = buy_mask | sell_mask
        signal_df = df.loc[signal_mask]
        buy_payload_df = df.loc[buy_mask]
    else:
        dir_series = df[SIGNAL_COL_DIRECTION]
        signal_df = df[dir_series.isin((DIRECTION_BUY, DIRECTION_SELL))]
        buy_payload_df = df[dir_series == DIRECTION_BUY]
    if signal_df.empty:
        return signal_df, signal_df

    if buy_payload_df is None:
        buy_payload_df = signal_df
    if buy_payload_df.empty:
        buy_payload_df = signal_df.iloc[0:0]

    sig_cols: list[str] = []
    for c in [COL_TRADE_DATE, COL_STOCK_CODE, SIGNAL_COL_DIRECTION]:
        if c in buy_payload_df.columns and c not in sig_cols:
            sig_cols.append(c)
    if "time_ok" in buy_payload_df.columns and "time_ok" not in sig_cols:
        sig_cols.append("time_ok")
    for c, _asc in spec.sort_spec:
        if c in buy_payload_df.columns and c not in sig_cols:
            sig_cols.append(c)
    extra_cols = [c for c in buy_payload_df.columns if c not in sig_cols]
    signal_payload = buy_payload_df.loc[:, sig_cols + extra_cols]
    signal_payload = _attach_signal_payload_industry(
        signal_payload,
        stock_industry_map=stock_industry_map,
    )
    signal_payload.attrs[SIGNAL_NORMALIZED_ATTR] = True
    signal_payload.attrs[SIGNAL_SORTED_DATE_CODE_ATTR] = True
    return signal_df, signal_payload


def _write_signal_and_price_outputs(
    *,
    cfg,
    write_outputs: bool,
    fast_pipeline: bool,
    stock_code: str,
    signal_payload: pd.DataFrame,
    df_price: pd.DataFrame,
) -> None:
    if write_outputs:
        os.makedirs(cfg.paths.signal_data, exist_ok=True)
        signal_payload.to_csv(
            str(Path(cfg.paths.signal_data) / f"{stock_code}_signal.csv"),
            index=False,
        )

    if write_outputs:
        os.makedirs(cfg.paths.stock_data, exist_ok=True)
        df_price.to_csv(
            str(Path(cfg.paths.stock_data) / f"{stock_code}_data.csv"),
            index=False,
        )


def _resolve_trade_window(
    *,
    cfg,
    stock_code: str,
    start_time: str,
    end_time: str,
    offset_days: int,
    offset_clamp_log: bool | None = None,
) -> tuple[str, str, pd.Timestamp | None, pd.Timestamp | None]:
    start_eval = None
    end_eval = None
    if offset_days > 0:
        start_eval = pd.to_datetime(start_time, format="%Y%m%d", errors="raise").normalize()
        end_eval = pd.to_datetime(end_time, format="%Y%m%d", errors="raise").normalize()

    start_time_read = start_time
    end_time_read = end_time
    if offset_days > 0:
        start_time_read, end_time_read = compute_trade_date_offset(
            start_time,
            end_time,
            offset_days,
            cfg=cfg,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=stock_code,
            offset_clamp_log=offset_clamp_log,
        )

    return start_time_read, end_time_read, start_eval, end_eval


def _read_price_df(
    *,
    stock_code: str,
    start_time_read: str,
    end_time_read: str,
    cfg=None,
    price_cache: Any | None = None,
) -> tuple[pd.DataFrame, float]:
    t_read_start = time.perf_counter()
    cached_df = None
    if price_cache is not None:
        if hasattr(price_cache, "slice_df"):
            cached_df = price_cache.slice_df(
                str(stock_code).strip(),
                start_time_read,
                end_time_read,
            )
        elif isinstance(price_cache, Mapping):
            cached_df = price_cache.get(str(stock_code).strip())
    if cached_df is not None:
        if "trade_date" not in cached_df.columns:
            raise DataValidationError(f"{stock_code}: price_cache 缺少 trade_date 列。")
        if hasattr(price_cache, "slice_df"):
            df = cached_df.reset_index(drop=True)
        else:
            start_ts = pd.to_datetime(start_time_read, format="%Y%m%d", errors="raise").normalize()
            end_ts = pd.to_datetime(end_time_read, format="%Y%m%d", errors="raise").normalize()
            trade_dates = cached_df["trade_date"]
            if not pd.api.types.is_datetime64_any_dtype(trade_dates):
                trade_dates = pd.to_datetime(trade_dates, errors="raise").dt.normalize()
            mask = (trade_dates >= start_ts) & (trade_dates <= end_ts)
            df = cached_df.loc[mask].reset_index(drop=True)
        if df.empty:
            raise PriceDataError(
                f"price_cache 查询结果为空: symbol_code={stock_code!r} "
                f"start_date={start_time_read!r} end_date={end_time_read!r}"
            )
    else:
        symbol_types = ["stock"]
        if _is_probable_index_code(stock_code):
            symbol_types.append("index")

        last_error: Exception | None = None
        for symbol_type in symbol_types:
            try:
                df = read_ohlcv_from_mysql(
                    stock_code,
                    symbol_type,
                    start_date=start_time_read,
                    end_date=end_time_read,
                    cfg=cfg,
                )
                break
            except Exception as exc:
                last_error = exc
                if symbol_type != "stock" or not _is_expected_missing_data_error(exc):
                    raise
        else:
            if last_error is not None:
                raise last_error
            raise PriceDataError(f"读取行情失败: symbol_code={stock_code!r}")
    t_read_sec = time.perf_counter() - t_read_start
    return df, t_read_sec


def _apply_trade_func_and_state_machine(
    df: pd.DataFrame,
    *,
    trade_func: callable,
    spec,
    cfg=None,
    stock_code: str,
    offset_days: int,
    start_eval: pd.Timestamp | None,
    end_eval: pd.Timestamp | None,
    shift_t1_sell: bool = False,
    allow_terminal_buy: bool = False,
    aggregate_t1_stats: bool = True,
) -> tuple[pd.DataFrame | None, float, float, dict, str | None]:
    t1_stats = {"shift": 0, "shift_fail": 0}
    try:
        from core.trade_state_machine import get_t1_stats, reset_t1_stats
    except Exception:
        reset_t1_stats = None
        get_t1_stats = None

    if reset_t1_stats is not None:
        reset_t1_stats()
    t_trade_start = time.perf_counter()
    try:
        df = trade_func(df)
    except Exception as e:
        raise StrategyError(f"{stock_code}: trade_function 执行失败: {e}") from e
    t_trade_func_sec = time.perf_counter() - t_trade_start
    if df is None or df.empty:
        return None, t_trade_func_sec, 0.0, t1_stats, "trade_func_empty"

    df = _canonicalize_raw_signal_cols(df)
    df = _validate_trade_frame_contract(df, stock_code=stock_code)

    eval_mask = None
    if offset_days > 0 and "trade_date" in df.columns and start_eval is not None:
        eval_mask = (df["trade_date"] >= start_eval) & (df["trade_date"] <= end_eval)

    if not {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW}.issubset(df.columns):
        raise DataValidationError(f"{stock_code}: 策略必须输出 {SIGNAL_COL_BUY_RAW}/{SIGNAL_COL_SELL_RAW}（小写）")

    buy_raw = df[SIGNAL_COL_BUY_RAW].fillna(False).to_numpy(dtype=bool)
    sell_raw = df[SIGNAL_COL_SELL_RAW].fillna(False).to_numpy(dtype=bool)

    if spec.use_index_timing and "time_ok" in df.columns:
        time_ok_mask = df["time_ok"].fillna(False).to_numpy(dtype=bool)
        if len(time_ok_mask) != len(buy_raw):
            raise DataValidationError(f"{stock_code}: time_ok 长度与信号不一致（{len(time_ok_mask)} vs {len(buy_raw)}）。")
        buy_raw = np.logical_and(buy_raw, time_ok_mask)

    if reset_t1_stats is not None:
        reset_t1_stats()
    if eval_mask is not None:
        inside = eval_mask.to_numpy(dtype=bool)
        buy_raw = np.logical_and(buy_raw, inside)
        sell_raw = np.logical_and(sell_raw, inside)
        end_mask = (df["trade_date"] == end_eval).to_numpy(dtype=bool)
        buy_raw = np.logical_and(buy_raw, ~end_mask)

    code_val = str(df["stock_code"].iloc[0]) if "stock_code" in df.columns and len(df) > 0 else ""
    t_state_start = time.perf_counter()
    buy_trade, sell_trade = _apply_trade_state_machine(
        buy_raw,
        sell_raw,
        trade_dates=None,
        stock_code=code_val,
        print_on_shift=False,
        shift_t1_sell=bool(shift_t1_sell),
        allow_terminal_buy=bool(allow_terminal_buy),
        aggregate_t1_stats=bool(aggregate_t1_stats),
        cfg=cfg,
    )
    t_state_machine_sec = time.perf_counter() - t_state_start

    df[SIGNAL_COL_BUY_RAW] = buy_raw
    df[SIGNAL_COL_SELL_RAW] = sell_raw
    df[SIGNAL_COL_BUY] = buy_trade
    df[SIGNAL_COL_SELL] = sell_trade
    direction_arr = np.full(len(df), "", dtype=object)
    direction_arr[buy_trade] = DIRECTION_BUY
    direction_arr[sell_trade] = DIRECTION_SELL
    df[SIGNAL_COL_DIRECTION] = direction_arr

    if eval_mask is not None:
        df = df.loc[eval_mask].copy()
        if df.empty:
            return None, t_trade_func_sec, t_state_machine_sec, t1_stats, "trade_func_empty"

    if get_t1_stats is not None:
        t1_stats = get_t1_stats()

    df = normalize_trade_output(
        df,
        sort_spec=spec.sort_spec,
        assume_signal_normalized=True,
        apply_timing_in_trade_function=bool(getattr(cfg.run, "apply_timing_in_trade_function", False)),
        use_index_timing=bool(getattr(spec, "use_index_timing", False)),
    )

    sort_cols = [c for c, _asc in spec.sort_spec if c and str(c).lower() not in {"trade_date"}]
    missing_cols = [c for c in sort_cols if c not in df.columns]
    if missing_cols:
        raise DataValidationError(f"{stock_code}: 缺少 TopN 排序列 {missing_cols}")
    df.attrs[SIGNAL_NORMALIZED_ATTR] = True
    df.attrs[SIGNAL_SORTED_DATE_CODE_ATTR] = True

    return df, t_trade_func_sec, t_state_machine_sec, t1_stats, None


def backtest_one_stock(
    stock_code: str,
    start_time: str,
    end_time: str,
    trade_func: callable | None,
    strategy=None,
    verbose: bool = False,
    compute_metrics: bool = True,
    return_payload: bool = False,
    return_status: bool = False,
    execution_policy=None,
    resolved_window: tuple[str, str, pd.Timestamp | None, pd.Timestamp | None] | None = None,
    strategy_module_name: str | None = None,
    aggregate_t1_stats: bool = True,
    offset_clamp_log: bool = True,
    include_detail_outputs: bool = True,
    cfg=None,
    spec=None,
    price_cache: object | None = None,
    stock_industry_map: Mapping[str, object] | None = None,
) -> Optional[Dict[str, Any]]:
    """
    单票回测。
    """
    if cfg is None:
        raise ConfigurationError("backtest_one_stock 需要显式传入 cfg。")
    if execution_policy is None:
        raise ConfigurationError("backtest_one_stock 需要显式传入 execution_policy。")
    strategy = _ensure_strategy_ready(
        strategy=strategy,
        trade_func=trade_func,
        strategy_module_name=strategy_module_name,
        cfg=cfg,
    )
    trade_func = resolve_trade_callable(
        trade_func=trade_func,
        strategy=strategy,
        strategy_module_name=strategy_module_name,
        cfg=cfg,
    )
    if spec is None:
        raise ConfigurationError("backtest_one_stock 需要显式传入 spec。")
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    collect_warmup_shortfall = bool(offset_days > 0 and (not bool(cfg.run.quiet)))
    t_read_sec = 0.0
    t_trade_func_sec = 0.0
    t_state_machine_sec = 0.0
    start_eval = None
    end_eval = None
    warmup_shortfall_info = None

    def _skip(reason: str, err: Optional[Exception] = None) -> Optional[Dict[str, Any]]:
        if not return_status:
            return None
        payload = {
            "_skip_reason": str(reason),
            "stock_code": stock_code,
        }
        if t_read_sec > 0:
            payload["_t_read_sec"] = float(t_read_sec)
        if t_trade_func_sec > 0:
            payload["_t_trade_func_sec"] = float(t_trade_func_sec)
        if t_state_machine_sec > 0:
            payload["_t_state_machine_sec"] = float(t_state_machine_sec)
        if warmup_shortfall_info is not None:
            payload["_warmup_shortfall"] = warmup_shortfall_info
        if err is not None:
            payload["_skip_error"] = str(err)
        return payload

    if resolved_window is not None:
        start_time_read, end_time_read, start_eval, end_eval = resolved_window
    else:
        try:
            start_time_read, end_time_read, start_eval, end_eval = _resolve_trade_window(
                cfg=cfg,
                stock_code=stock_code,
                start_time=start_time,
                end_time=end_time,
                offset_days=offset_days,
                offset_clamp_log=offset_clamp_log,
            )
        except Exception as e:
            raise ConfigurationError(f"{stock_code}: 计算预热交易日失败: {e}") from e

    try:
        df, t_read_sec = _read_price_df(
            stock_code=stock_code,
            start_time_read=start_time_read,
            end_time_read=end_time_read,
            cfg=cfg,
            price_cache=price_cache,
        )
    except Exception as e:
        if _is_expected_missing_data_error(e):
            if verbose:
                log_warn(f"{stock_code}: 读取数据失败（可跳过） - {e}")
            return _skip("read_fail", e)
        raise

    if df is None or df.empty:
        return _skip("empty_price_df")

    if bool(cfg.run.check_trade_calendar) and (not bool(cfg.run.quiet)):
        start_ts = pd.to_datetime(start_time_read, format="%Y%m%d", errors="raise").normalize()
        end_ts = pd.to_datetime(end_time_read, format="%Y%m%d", errors="raise").normalize()
        _check_trade_calendar(
            df,
            stock_code=stock_code,
            start_eval=start_eval,
            end_eval=end_eval,
            start_ts=start_ts,
            end_ts=end_ts,
            cfg=cfg,
        )
    if collect_warmup_shortfall:
        warmup_shortfall_info = _collect_warmup_shortfall(
            df,
            stock_code=stock_code,
            start_eval=start_eval,
            offset_days=offset_days,
        )

    shift_t1_sell = bool(getattr(execution_policy, "shift_t1_sell", False))
    if str(getattr(execution_policy, "sell_timing", "")).lower() == "next_open":
        shift_t1_sell = False
    allow_terminal_buy = str(getattr(execution_policy, "buy_timing", "")).lower() == "signal_close"
    df, t_trade_func_sec, t_state_machine_sec, t1_stats, skip_reason = _apply_trade_func_and_state_machine(
        df,
        trade_func=trade_func,
        spec=spec,
        cfg=cfg,
        stock_code=stock_code,
        offset_days=offset_days,
        start_eval=start_eval,
        end_eval=end_eval,
        shift_t1_sell=shift_t1_sell,
        allow_terminal_buy=allow_terminal_buy,
        aggregate_t1_stats=aggregate_t1_stats,
    )
    if skip_reason:
        return _skip(skip_reason)

    signal_df, signal_payload = _build_signal_payload(
        df,
        spec,
        stock_industry_map=stock_industry_map,
    )
    if signal_df.empty:
        if verbose:
            log_info(f"{stock_code}: 没有交易信号,跳过回测")
        return _skip("no_signal")

    price_cols = [
        c
        for c in ("trade_date", "stock_code", "stock_name", "open", "close", "high", "low", "direction", "volume")
        if c in df.columns
    ]
    df_price = df.loc[:, price_cols]
    if not isinstance(df_price.index, pd.RangeIndex):
        df_price = df_price.reset_index(drop=True)
    if fast_pipeline:
        if COL_STOCK_CODE in df_price.columns and not isinstance(df_price[COL_STOCK_CODE].dtype, pd.CategoricalDtype):
            df_price[COL_STOCK_CODE] = df_price[COL_STOCK_CODE].astype("category")
        if SIGNAL_COL_DIRECTION in df_price.columns and not isinstance(df_price[SIGNAL_COL_DIRECTION].dtype, pd.CategoricalDtype):
            df_price[SIGNAL_COL_DIRECTION] = df_price[SIGNAL_COL_DIRECTION].astype("category")
    df_price.attrs["_normalized_price_frame"] = True

    _write_signal_and_price_outputs(
        cfg=cfg,
        write_outputs=write_outputs,
        fast_pipeline=fast_pipeline,
        stock_code=stock_code,
        signal_payload=signal_payload,
        df_price=df_price,
    )

    if write_outputs:
        build_trades_from_signals(
            df_price,
            stock_code=stock_code,
            execution_policy=execution_policy,
            cfg=cfg,
        )

    if compute_metrics:
        return_details = bool(return_payload and include_detail_outputs)
        summary, trades_df, equity_curve = backtest_results(
            df_price,
            initial_capital=1,
            stock_code=None if fast_pipeline else stock_code,
            execution_policy=execution_policy,
            return_details=return_details,
            cfg=cfg,
        )
        summary["stock_code"] = stock_code
        summary["_t1_shift_cnt"] = int(t1_stats.get("shift", 0))
        summary["_t1_shift_fail_cnt"] = int(t1_stats.get("shift_fail", 0))
        if t_read_sec > 0:
            summary["_t_read_sec"] = float(t_read_sec)
        if t_trade_func_sec > 0:
            summary["_t_trade_func_sec"] = float(t_trade_func_sec)
        if t_state_machine_sec > 0:
            summary["_t_state_machine_sec"] = float(t_state_machine_sec)
        if warmup_shortfall_info is not None:
            summary["_warmup_shortfall"] = warmup_shortfall_info
        code_val = summary.get("代码")
        if is_empty_value(code_val):
            summary["代码"] = stock_code

        if return_payload:
            has_buy = False
            if SIGNAL_COL_DIRECTION in signal_payload.columns:
                has_buy = bool((signal_payload[SIGNAL_COL_DIRECTION] == DIRECTION_BUY).any())
            else:
                has_buy = bool(not signal_payload.empty)
            payload = {
                "summary": summary,
                "stock_code": stock_code,
                "signal_df": signal_payload,
            }
            if has_buy:
                payload["price_df"] = df_price
            else:
                payload["price_df"] = None
            if return_details:
                payload["trades_df"] = trades_df
                payload["equity_curve"] = equity_curve
            return payload
        return summary

    buy_cnt = int((signal_df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY).sum()) if SIGNAL_COL_DIRECTION in signal_df.columns else int(len(signal_df))
    sell_cnt = int((signal_df[SIGNAL_COL_DIRECTION] == DIRECTION_SELL).sum()) if SIGNAL_COL_DIRECTION in signal_df.columns else 0
    summary = {
        "stock_code": stock_code,
        "代码": stock_code,
        "买入信号数": buy_cnt,
        "卖出信号数": sell_cnt,
    }
    summary["_t1_shift_cnt"] = int(t1_stats.get("shift", 0))
    summary["_t1_shift_fail_cnt"] = int(t1_stats.get("shift_fail", 0))
    if t_read_sec > 0:
        summary["_t_read_sec"] = float(t_read_sec)
    if t_trade_func_sec > 0:
        summary["_t_trade_func_sec"] = float(t_trade_func_sec)
    if t_state_machine_sec > 0:
        summary["_t_state_machine_sec"] = float(t_state_machine_sec)
    if warmup_shortfall_info is not None:
        summary["_warmup_shortfall"] = warmup_shortfall_info
    if fast_pipeline:
        has_buy = bool(buy_cnt > 0)
        if return_payload:
            return {
                "summary": summary,
                "stock_code": stock_code,
                "signal_df": signal_payload,
                "price_df": df_price if has_buy else None,
            }
    return summary
