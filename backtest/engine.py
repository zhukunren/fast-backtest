"""
回测引擎 - 单票回测核心逻辑
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Optional, Dict, Any, Tuple

import numpy as np
import pandas as pd

from config import get_config
from core import (
    get_strategy_spec, get_strategy_module, set_strategy_module, MemoryStore, normalize_trade_output,
    SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_BUY, SIGNAL_COL_SELL, SIGNAL_COL_DIRECTION,
    DIRECTION_BUY, DIRECTION_SELL, ExecutionPolicy,
    COL_TRADE_DATE, COL_STOCK_CODE, DEFAULT_TRADE_CALENDAR_MISSING_WARN_RATIO, STOP_LOSS_THRESHOLD, FLOAT_TOLERANCE,
    PriceDataError,
)
from core.global_store import require_store
from core.pipeline_io import is_fast_pipeline, should_write_outputs
from core.logging_utils import log_info, log_warn
from core.data_utils import assert_sorted_unique_index
from core.validation import maybe_validate_trade_records
from core.validators import normalize_direction_series, is_empty_value
from core.execution_policy import get_execution_policy
from core.returns_calculator import compute_positions_and_returns
from core.strategy_spec import StrategySpec
from core.exceptions import DataValidationError, StrategyError, ConfigurationError
from core.schema import SIGNAL_NORMALIZED_ATTR, SIGNAL_SORTED_DATE_CODE_ATTR
from data import read_ohlcv_from_mysql, compute_trade_date_offset, get_trade_days_cached
from strategies import load_strategy
from .state_machine import apply_trade_state_machine

_STRATEGY_READY = False
_STRATEGY_TOKEN = None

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


def _strategy_token_from(
    trade_func=None,
    strategy_module_name: str | None = None,
) -> tuple[str, str]:
    if trade_func is not None and hasattr(trade_func, "__self__") and trade_func.__self__ is not None:
        return ("bound", str(id(trade_func.__self__)))
    if trade_func is not None:
        return ("func", str(id(trade_func)))
    if strategy_module_name:
        return ("module", str(strategy_module_name))
    cfg = get_config()
    return ("module", str(cfg.strategy.module))


def _ensure_strategy_ready(trade_func=None, strategy_module_name: str | None = None) -> None:
    global _STRATEGY_READY, _STRATEGY_TOKEN
    token = _strategy_token_from(trade_func, strategy_module_name=strategy_module_name)
    if _STRATEGY_READY and _STRATEGY_TOKEN == token:
        return

    if trade_func is not None and hasattr(trade_func, "__self__") and trade_func.__self__ is not None:
        set_strategy_module(trade_func.__self__)
        _STRATEGY_READY = True
        _STRATEGY_TOKEN = token
        return

    if trade_func is not None:
        try:
            get_strategy_module()
            _STRATEGY_READY = True
            _STRATEGY_TOKEN = token
            return
        except Exception:
            pass

    module_name = str(strategy_module_name or "").strip()
    if not module_name:
        cfg = get_config()
        module_name = str(cfg.strategy.module)
    strategy = load_strategy(module_name)
    set_strategy_module(strategy)
    _STRATEGY_READY = True
    _STRATEGY_TOKEN = token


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
    # quiet 模式优先吞吐，跳过逐票交易日历缺失诊断。
    if bool(cfg.run.quiet):
        return
    try:
        if COL_TRADE_DATE not in df.columns:
            raise ValueError(f"缺少 {COL_TRADE_DATE} 列")
        df_days = df[COL_TRADE_DATE]
        if not pd.api.types.is_datetime64_any_dtype(df_days):
            df_days = pd.to_datetime(df_days, errors="raise").dt.normalize()
        if df_days.isna().any():
            raise ValueError(f"{COL_TRADE_DATE} 存在 NaT")

        check_start = start_eval if start_eval is not None else start_ts
        check_end = end_eval if end_eval is not None else end_ts
        trade_days = get_trade_days_cached(
            check_start.strftime("%Y%m%d"),
            check_end.strftime("%Y%m%d"),
            exchange=cfg.tushare.exchange or "",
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
        raise ValueError(f"{stock_code}: {COL_TRADE_DATE} 存在 NaT（示例：{bad}）")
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
    # 快路径：已是 datetime64 时避免每票 copy+normalize。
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


def _build_signal_payload(df: pd.DataFrame, spec: StrategySpec) -> tuple[pd.DataFrame, pd.DataFrame]:
    buy_payload_df: pd.DataFrame | None = None
    if {SIGNAL_COL_BUY, SIGNAL_COL_SELL}.issubset(df.columns):
        buy_mask = df[SIGNAL_COL_BUY].fillna(False).to_numpy(dtype=bool)
        sell_mask = df[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool)
        signal_mask = buy_mask | sell_mask
        signal_df = df.loc[signal_mask]
        buy_payload_df = df.loc[buy_mask]
    else:
        dir_series = df[SIGNAL_COL_DIRECTION]
        signal_df = df[dir_series.isin([DIRECTION_BUY, DIRECTION_SELL])]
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
    signal_payload = buy_payload_df.loc[:, sig_cols]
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
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=stock_code,
        )

    return start_time_read, end_time_read, start_eval, end_eval


def _read_price_df(
    *,
    stock_code: str,
    start_time_read: str,
    end_time_read: str,
) -> tuple[pd.DataFrame, float]:
    t_read_start = time.perf_counter()
    df = read_ohlcv_from_mysql(
        stock_code,
        "stock",
        start_date=start_time_read,
        end_date=end_time_read,
    )
    t_read_sec = time.perf_counter() - t_read_start
    return df, t_read_sec


def _apply_trade_func_and_state_machine(
    df: pd.DataFrame,
    *,
    trade_func: callable,
    spec,
    stock_code: str,
    offset_days: int,
    start_eval: pd.Timestamp | None,
    end_eval: pd.Timestamp | None,
) -> tuple[pd.DataFrame | None, float, float, dict, str | None]:
    t1_stats = {"shift": 0, "shift_fail": 0}
    try:
        from backtest.state_machine import reset_t1_stats, get_t1_stats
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

    # 将择时过滤移至 trade_function 之后，统一在此处应用（若启用）
    if spec.use_index_timing and "time_ok" in df.columns:
        time_ok_mask = df["time_ok"].fillna(False).to_numpy(dtype=bool)
        if len(time_ok_mask) != len(buy_raw):
            raise DataValidationError(f"{stock_code}: time_ok 长度与信号不一致（{len(time_ok_mask)} vs {len(buy_raw)}）。")
        buy_raw = np.logical_and(buy_raw, time_ok_mask)

    if reset_t1_stats is not None:
        reset_t1_stats()
    if eval_mask is not None:
        outside = ~eval_mask.to_numpy()
        if outside.any():
            buy_raw[outside] = False
            sell_raw[outside] = False
        end_mask = (df["trade_date"] == end_eval).to_numpy()
        if end_mask.any():
            buy_raw[end_mask] = False

    from backtest.state_machine import apply_trade_state_machine

    code_val = str(df["stock_code"].iloc[0]) if "stock_code" in df.columns and len(df) > 0 else ""
    t_state_start = time.perf_counter()
    buy_trade, sell_trade = apply_trade_state_machine(
        buy_raw,
        sell_raw,
        trade_dates=None,
        stock_code=code_val,
        print_on_shift=False,
    )
    t_state_machine_sec = time.perf_counter() - t_state_start

    df[SIGNAL_COL_BUY_RAW] = buy_raw
    df[SIGNAL_COL_SELL_RAW] = sell_raw
    df[SIGNAL_COL_BUY] = buy_trade
    df[SIGNAL_COL_SELL] = sell_trade
    direction_arr = np.full(len(df), "", dtype=object)
    direction_arr[np.asarray(buy_trade, dtype=bool)] = DIRECTION_BUY
    direction_arr[np.asarray(sell_trade, dtype=bool)] = DIRECTION_SELL
    df[SIGNAL_COL_DIRECTION] = direction_arr

    if eval_mask is not None:
        df = df.loc[eval_mask].copy()
        if df.empty:
            return None, t_trade_func_sec, t_state_machine_sec, t1_stats, "trade_func_empty"

    if get_t1_stats is not None:
        t1_stats = get_t1_stats()

    df = normalize_trade_output(df, sort_spec=spec.sort_spec, assume_signal_normalized=True)

    sort_cols = [c for c, _asc in spec.sort_spec if c and str(c).lower() not in {"trade_date"}]
    missing_cols = [c for c in sort_cols if c not in df.columns]
    if missing_cols:
        raise DataValidationError(f"{stock_code}: 缺少 TopN 排序列 {missing_cols}")
    df.attrs[SIGNAL_NORMALIZED_ATTR] = True
    df.attrs[SIGNAL_SORTED_DATE_CODE_ATTR] = True

    return df, t_trade_func_sec, t_state_machine_sec, t1_stats, None


def build_trades_from_signals(
    df: pd.DataFrame,
    signal_df: pd.DataFrame | None = None,
    stock_code: str | None = None,
    use_stop_loss: bool = False,
    execution_policy: ExecutionPolicy | None = None,
) -> pd.DataFrame:
    """
    从买卖信号构建交易详细记录

    核心逻辑：遍历时间序列，根据 direction 列信号执行交易，记录每笔完整交易。

    交易执行规则（状态机）：
    ```
    状态     信号      执行                  下一状态
    -----   ------    ---               ----------
    空仓     buy      T+1 open 建仓      持仓
    持仓     sell     T+1 open 平仓      空仓（或close_price则T close）
    持仓     无信号   继续持仓            持仓
    持仓     (最后)   使用最后close平仓   空仓
    ```

    风险控制：
    - use_stop_loss=True: 启用 7% 硬止损（当收益 < -7% 时强制平仓）
    - 默认信号驱动，无自动止损

    执行时机：
    - buy 信号：在信号日的次日（T+1）open 价格成交
    - sell 信号：
      - 若 sell_timing="next_open"（默认）：T+1 open 平仓
      - 若 sell_timing="close_price"：T close 平仓

    输出字段：
    - 买入日/价: 建仓日期和价格
    - 卖出日/价: 平仓日期和价格
    - 持仓日: 持仓天数（交易日计）
    - 盈亏: 交易收益率 = (exit_price / entry_price) - 1
    - 买卖原因: 记录是信号还是其他原因（如 stop_loss, final_exit）

    Args:
        df: OHLCV数据，必需列：open, close, direction（或由 signal_df 提供）
            索引必须是 trade_date（datetime）或可转换为 datetime
        signal_df: 可选的外部信号源，若提供则覆盖 df 的 direction 列
        stock_code: 股票代码，若提供则自动保存交易记录到 CSV
        use_stop_loss: 是否启用 7% 硬止损（默认 False）

    Returns:
        交易DataFrame，每行一笔交易，包含：
        [买入日, 买入原因, 买入价, 卖出日, 卖出原因, 卖出价, 持仓日, 盈亏]

        盈亏为收益率（-0.07 表示 -7%, 0.15 表示 +15%）

    Raises:
        KeyError: 如果缺少 direction 列

    Examples:
        >>> trades = build_trades_from_signals(df, stock_code='000001.SZ')
        >>> print(f"总交易数: {len(trades)}")
        >>> print(f"平均收益: {trades['盈亏'].mean():.2%}")
        >>> # 输出: trades.csv 已保存到 cfg.paths.trade_data
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()
    if execution_policy is None:
        execution_policy = get_execution_policy()
    policy = execution_policy

    if COL_TRADE_DATE in df.columns:
        df = df.set_index(COL_TRADE_DATE)
    df.index = pd.to_datetime(df.index)
    df.sort_index(inplace=True)
    assert_sorted_unique_index(df, name="trade_date")

    if signal_df is not None:
        sig = signal_df.copy()
        sig.columns = sig.columns.astype(str).str.lower()
        if COL_TRADE_DATE in sig.columns:
            sig = sig.set_index(COL_TRADE_DATE)
        sig.index = pd.to_datetime(sig.index)
        sig.sort_index(inplace=True)
        assert_sorted_unique_index(sig, name="trade_date")
        if SIGNAL_COL_DIRECTION not in sig.columns:
            raise KeyError("signal_df 必须包含 'direction' 列。")
        df[SIGNAL_COL_DIRECTION] = sig[SIGNAL_COL_DIRECTION].reindex(df.index)
    elif SIGNAL_COL_DIRECTION not in df.columns:
        raise KeyError("df 必须包含 'direction' 列，或提供 signal_df（含 direction）。")

    directions = normalize_direction_series(df[SIGNAL_COL_DIRECTION]).to_numpy()
    dates = df.index.to_list()
    n = len(df)

    opens = df['open'].to_numpy(dtype="float64", copy=False)
    closes = df['close'].to_numpy(dtype="float64", copy=False)

    def _calc_return(entry_val: float, exit_val: float) -> float:
        entry_f = float(entry_val)
        if abs(entry_f) <= FLOAT_TOLERANCE:
            return 0.0
        return float(float(exit_val) / entry_f - 1.0)

    # 若已有执行信号列，复用，避免重复应用状态机
    buy_exec = None
    sell_exec = None
    if signal_df is not None:
        if SIGNAL_COL_BUY in sig.columns and SIGNAL_COL_SELL in sig.columns:
            buy_exec = sig[SIGNAL_COL_BUY].reindex(df.index).fillna(False).to_numpy(dtype=bool)
            sell_exec = sig[SIGNAL_COL_SELL].reindex(df.index).fillna(False).to_numpy(dtype=bool)
    elif SIGNAL_COL_BUY in df.columns and SIGNAL_COL_SELL in df.columns:
        buy_exec = df[SIGNAL_COL_BUY].fillna(False).to_numpy(dtype=bool)
        sell_exec = df[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool)

    if buy_exec is None or sell_exec is None:
        # 统一状态机产出的执行信号
        buy_raw = directions == DIRECTION_BUY
        sell_raw = directions == DIRECTION_SELL
        trade_dates = df.index.strftime("%Y-%m-%d").to_numpy()
        buy_exec, sell_exec = apply_trade_state_machine(
            buy_raw,
            sell_raw,
            trade_dates=trade_dates,
            stock_code=stock_code,
            print_on_shift=False,
            shift_t1_sell=bool(getattr(policy, "shift_t1_sell", False)),
        )

    trades = []
    holding = False
    entry_idx = entry_price = None
    skipped_last_buy = 0
    orphan_sell = 0

    for i in range(n):
        if not holding and buy_exec[i]:
            # T+1：信号日买入在下一交易日开盘成交
            if i < n - 1:
                entry_idx = i + 1
                entry_price = opens[entry_idx]
                holding = True
            else:
                skipped_last_buy += 1
            continue

        if not holding and sell_exec[i]:
            orphan_sell += 1
            continue

        if holding:
            if use_stop_loss:
                current_price = closes[i]
                drawdown = (current_price / entry_price - 1)
                if drawdown <= STOP_LOSS_THRESHOLD:
                    exit_idx = i
                    exit_price = current_price
                    trades.append({
                        'entry_date': dates[entry_idx],
                        'entry_price': entry_price,
                        'exit_date': dates[exit_idx],
                        'exit_price': exit_price,
                        'hold_days': exit_idx - entry_idx,
                        'return': _calc_return(entry_price, exit_price),
                        'buy_reason': 'signal',
                        'sell_reason': 'stop_loss'
                    })
                    holding = False
                    entry_idx = entry_price = None
                    continue

            if sell_exec[i]:
                if policy.sell_timing == "next_open" and i < n - 1:
                    exit_idx = i + 1
                    exit_price = opens[exit_idx]
                else:
                    exit_idx = i
                    exit_price = closes[exit_idx]
                trades.append({
                    'entry_date': dates[entry_idx],
                    'entry_price': entry_price,
                    'exit_date': dates[exit_idx],
                    'exit_price': exit_price,
                    'hold_days': exit_idx - entry_idx,
                    'return': _calc_return(entry_price, exit_price),
                    'buy_reason': 'signal',
                    'sell_reason': 'signal'
                })
                holding = False
                entry_idx = entry_price = None

    if holding:
        exit_idx = n - 1
        exit_price = closes[exit_idx]
        trades.append({
            'entry_date': dates[entry_idx],
            'entry_price': entry_price,
            'exit_date': dates[exit_idx],
            'exit_price': exit_price,
            'hold_days': exit_idx - entry_idx,
            'return': _calc_return(entry_price, exit_price),
            'buy_reason': 'signal',
            'sell_reason': 'final_exit'
        })

    trades_df = pd.DataFrame(trades).rename(columns={
        'entry_date': '买入日',
        'buy_reason': '买入原因',
        'entry_price': '买入价',
        'exit_date': '卖出日',
        'sell_reason': '卖出原因',
        'exit_price': '卖出价',
        'hold_days': '持仓日',
        'return': '盈亏'
    })

    maybe_validate_trade_records(trades_df, source=f"engine.build_trades_from_signals:{stock_code or ''}".strip(":"))

    if stock_code is not None:
        cfg = get_config()
        os.makedirs(cfg.paths.trade_data, exist_ok=True)
        path = os.path.join(str(cfg.paths.trade_data), f"{stock_code}_trades.csv")
        trades_df.to_csv(path, index=False)
    if skipped_last_buy or orphan_sell:
        msg = []
        if skipped_last_buy:
            msg.append(f"末日买信号无法T+1执行 {skipped_last_buy}")
        if orphan_sell:
            msg.append(f"无持仓卖信号 {orphan_sell}")
        log_warn(f"[WARN] build_trades_from_signals: {'; '.join(msg)} stock={stock_code or 'UNKNOWN'}")

    return trades_df


def build_daily_equity_curve(
    df: pd.DataFrame,
    trades_df: pd.DataFrame,
    initial_capital: float = 1,
    execution_policy: ExecutionPolicy | None = None,
) -> pd.DataFrame:
    """
    从信号数据构建日度净值曲线

    核心算法：
    1. 从 direction 列提取买卖信号，构建持仓状态序列
    2. 根据执行策略（next_open/close_price）计算日收益
    3. 累积计算净值曲线

    持仓状态转换逻辑（状态机）：
    - prev=0（空仓），entry=True（买信号）→ curr=1（建仓）
    - prev=0（空仓），entry=True & exit=True & no_intraday → curr=1（建仓，当天卖出拒绝）
    - prev=1（持仓），exit=True（卖信号）→ curr=0（平仓）
    - 否则持有前一状态

    收益计算模式（基于 execution_policy）：
    1. next_open 模式（默认）：
       - 当天建仓：从 open 到 close（当日收益）
       - 持仓期间：close-to-close（隔日收益）
       - 当天平仓：从 open 到 close（平仓日收益）

    2. close_price 模式：
       - 所有情况：close-to-close（隔日收益）

    Args:
        df: OHLCV数据，必须包含 direction 列，索引为 trade_date
        trades_df: 交易记录（用于兼容性，当前未使用）
        initial_capital: 初始资金，默认 1.0（用于归一化）

    Returns:
        包含以下列的 DataFrame：
        - equity: 净值序列（考虑初始资金）
        - position: 持仓状态（0=空仓，1=持仓）
        - daily_return: 日收益率

    Raises:
        KeyError: 如果 df 缺少 direction 列

    Examples:
        >>> import pandas as pd
        >>> df = pd.DataFrame({
        ...     'open': [100, 101, 102],
        ...     'close': [101, 102, 101],
        ...     'direction': ['buy', '', 'sell']
        ... })
        >>> result = build_daily_equity_curve(df, None, initial_capital=10000)
        >>> print(result[['position', 'daily_return', 'equity']].head())
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()
    if execution_policy is None:
        execution_policy = get_execution_policy()
    policy = execution_policy

    if COL_TRADE_DATE in df.columns:
        df = df.set_index(COL_TRADE_DATE)

    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    df.sort_index(inplace=True)
    assert_sorted_unique_index(df, name="trade_date")

    if SIGNAL_COL_DIRECTION not in df.columns:
        raise KeyError("df 缺少 'direction' 列，无法构建净值曲线。")

    directions = normalize_direction_series(df[SIGNAL_COL_DIRECTION])
    n = len(df)

    # 若已有执行信号列，复用，避免重复应用状态机
    buy_trade = None
    sell_trade = None
    if SIGNAL_COL_BUY in df.columns and SIGNAL_COL_SELL in df.columns:
        buy_trade = df[SIGNAL_COL_BUY].fillna(False).to_numpy(dtype=bool)
        sell_trade = df[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool)
    if buy_trade is None or sell_trade is None:
        buy_raw = directions.eq(DIRECTION_BUY).to_numpy(dtype=bool)
        sell_raw = directions.eq(DIRECTION_SELL).to_numpy(dtype=bool)
        trade_dates = df.index.strftime("%Y-%m-%d").to_numpy()
        buy_trade, sell_trade = apply_trade_state_machine(
            buy_raw,
            sell_raw,
            trade_dates=trade_dates,
            stock_code=None,
            print_on_shift=False,
            shift_t1_sell=bool(getattr(policy, "shift_t1_sell", False)),
        )
        buy_trade = np.asarray(buy_trade, dtype=bool)
        sell_trade = np.asarray(sell_trade, dtype=bool)
    entry = np.zeros(n, dtype=bool)
    exit_ = np.zeros(n, dtype=bool)
    if n > 1:
        entry[1:] = buy_trade[:-1]
        exit_[1:] = sell_trade[:-1]

    allow_intraday = bool(getattr(policy, "allow_intraday", False))

    open_arr = df['open'].to_numpy(dtype="float64")
    close_arr = df['close'].to_numpy(dtype="float64")
    positions, _buy_exec, _sell_exec, daily_returns = compute_positions_and_returns(
        open_arr,
        close_arr,
        entry,
        exit_,
        allow_intraday=allow_intraday,
        sell_timing=str(getattr(policy, "sell_timing", "")),
    )

    growth = np.asarray(1.0 + daily_returns, dtype=np.longdouble)
    equity_curve = (
        np.cumprod(growth, dtype=np.longdouble) * np.longdouble(float(initial_capital))
    ).astype("float64")
    return pd.DataFrame(
        {'equity': equity_curve, 'position': positions, 'daily_return': daily_returns},
        index=df.index
    )


def backtest_results(
    df: pd.DataFrame,
    initial_capital: float = 1,
    stock_code: str | None = None,
    signal_df: pd.DataFrame | None = None,
    execution_policy: ExecutionPolicy | None = None,
) -> Tuple[Dict[str, Any], pd.DataFrame, pd.DataFrame]:
    """
    计算回测综合指标

    从价格数据和交易信号生成完整的回测报告，包括收益、风险、效率等指标。

    指标分类：

    1. **收益指标**：
       - 累计收益率: (end_equity - start_equity) / start_equity
       - 超额收益率: 策略收益 - 基准收益
       - 同期标的涨跌幅: 作为收益基准

    2. **交易统计**：
       - 交易笔数: 完整买卖对数
       - 胜率: 盈利交易数 / 总交易数
       - 单笔平均收益: 平均每笔交易的收益
       - 持仓/空仓天数

    3. **风险指标**：
       - 最大回撤: max((peak - value) / peak)，负数表示
       - 年化波动率: 日收益率标准差 * sqrt(252)

    4. **效率指标（风险调整收益）**：
       - 夏普比率（Sharpe）: (日均收益 / 日收益波动) * sqrt(252)，无风险利率=0
       - 信息比率（Information Ratio）: (日均超额收益 / 日超额收益波动) * sqrt(252)
       - 贝塔系数: 策略与基准的协方差 / 基准方差（衡量系统风险）

    Args:
        df: OHLCV数据，索引为 trade_date，必需列：open, close
        initial_capital: 初始资金，用于净值计算（默认 1.0，即100%收益率制）
        stock_code: 股票代码，仅用于结果标识
        signal_df: 可选的外部信号DataFrame，若提供则覆盖 df 的 direction 列

    Returns:
        元组 (result_dict, trades_df, equity_curve)：
        - result_dict: 所有指标的字典，含有 20+ 个关键指标
        - trades_df: 每笔交易的详细记录（entry_date, entry_price, exit_date, exit_price, 盈亏等）
        - equity_curve: 日度净值时间序列，含 equity, position, daily_return 列

    Raises:
        KeyError: 如果缺少必需列（direction）
        ValueError: 如果 trade_date 包含 NaT

    Notes:
        - 所有百分比指标自动格式化为 "X.XX%" 字符串
        - NaN 值表示无法计算（如胜率在无交易时）
        - 基准收益由 start_price 到 end_price 的涨跌幅定义

    Examples:
        >>> df_result, trades, equity = backtest_results(df, initial_capital=10000, stock_code='000001.SZ')
        >>> print(f"累计收益率: {df_result['累计收益率']}")
        >>> print(f"最大回撤: {df_result['最大回撤']}")
        >>> print(f"夏普比率: {df_result['年化夏普比率']}")
    """
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower()

    if COL_TRADE_DATE in df.columns:
        df[COL_TRADE_DATE] = pd.to_datetime(df[COL_TRADE_DATE], errors='raise')
        if df[COL_TRADE_DATE].isna().any():
            bad = df.loc[df[COL_TRADE_DATE].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"df.trade_date 存在 NaT: {bad}")
        df = df.set_index(COL_TRADE_DATE)

    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    df.sort_index(inplace=True)

    if signal_df is not None:
        sig = signal_df.copy()
        sig.columns = sig.columns.astype(str).str.lower()
        if COL_TRADE_DATE in sig.columns:
            sig[COL_TRADE_DATE] = pd.to_datetime(sig[COL_TRADE_DATE], errors='raise')
            sig = sig.set_index(COL_TRADE_DATE)
        if not isinstance(sig.index, pd.DatetimeIndex):
            sig.index = pd.to_datetime(sig.index)
        sig.sort_index(inplace=True)
        if SIGNAL_COL_DIRECTION not in sig.columns:
            raise KeyError("signal_df 必须包含 'direction' 列。")
        df[SIGNAL_COL_DIRECTION] = sig[SIGNAL_COL_DIRECTION].reindex(df.index)

    trades_df = build_trades_from_signals(df, stock_code=stock_code, execution_policy=execution_policy)
    equity_curve = build_daily_equity_curve(df, trades_df, initial_capital=initial_capital, execution_policy=execution_policy)

    first_day = df.index[0]
    last_day = df.index[-1]
    if 'open' in df.columns and 'close' in df.columns:
        start_price = df.loc[first_day, 'open']
        end_price = df.loc[last_day, 'close']
        benchmark_return = end_price / start_price - 1 if start_price != 0 else np.nan
    else:
        benchmark_return = np.nan

    start_equity = equity_curve['equity'].iloc[0]
    end_equity = equity_curve['equity'].iloc[-1]
    strategy_return = end_equity / start_equity - 1
    excess_return = strategy_return - benchmark_return if not np.isnan(benchmark_return) else np.nan

    if trades_df.empty:
        max_trade = min_trade = avg_trade = None
        num_trades = pos_trades = neg_trades = zero_trades = 0
        win_rate = None
    else:
        eps = 1e-8
        max_trade = trades_df['盈亏'].max()
        min_trade = trades_df['盈亏'].min()
        avg_trade = trades_df['盈亏'].mean()
        num_trades = len(trades_df)
        pos_trades = (trades_df['盈亏'] > 0).sum()
        neg_trades = (trades_df['盈亏'] < 0).sum()
        zero_trades = (trades_df['盈亏'].abs() <= eps).sum()
        win_rate = pos_trades / num_trades if num_trades else None

    if 'position' in equity_curve.columns:
        holding_days = int((equity_curve['position'] == 1).sum())
        noholding_days = int((equity_curve['position'] == 0).sum())
    else:
        holding_days = noholding_days = 0

    rolling_max = equity_curve['equity'].cummax()
    drawdown = equity_curve['equity'] / rolling_max - 1
    max_drawdown = drawdown.min()

    daily_returns = equity_curve['equity'].pct_change().fillna(0)
    sharpe_ratio = (daily_returns.mean() / daily_returns.std()) * np.sqrt(252) if daily_returns.std() != 0 else np.nan

    annual_volatility = daily_returns.std() * np.sqrt(252)
    benchmark_daily = df['close'].pct_change().fillna(0)
    daily_excess = daily_returns - benchmark_daily
    info_ratio = (daily_excess.mean() / daily_excess.std()) * np.sqrt(252) if daily_excess.std() != 0 else np.nan
    cov_val = np.cov(daily_returns.to_numpy(), benchmark_daily.to_numpy())[0, 1]
    var_bench = benchmark_daily.var()
    beta = cov_val / var_bench if var_bench != 0 else np.nan

    trade_mul = avg_trade * num_trades if avg_trade is not None else None

    result = {
        '代码': stock_code,
        '同期标的涨跌幅': benchmark_return,
        '累计收益率': strategy_return,
        '超额收益率': excess_return,
        '单笔交易最大收益': max_trade,
        '单笔交易最低收益': min_trade,
        '单笔平均收益率': avg_trade,
        '收益率为正的交易笔数': pos_trades,
        '收益率为负的交易笔数': neg_trades,
        '收益率为0的交易笔数': zero_trades,
        '持仓天数': holding_days,
        '空仓天数': noholding_days,
        '交易笔数': num_trades,
        '胜率': win_rate,
        '最大回撤': max_drawdown,
        '年化夏普比率': sharpe_ratio,
        '年化波动率': annual_volatility,
        '信息比率': info_ratio,
        '贝塔系数': beta,
        '单笔平均收益率*交易笔数': trade_mul
    }

    percent_keys = [
        '同期标的涨跌幅', '累计收益率', '超额收益率',
        '单笔交易最大收益', '单笔交易最低收益', '单笔平均收益率',
        '胜率', '最大回撤', '年化波动率'
    ]

    result = {
        k: f"{v * 100:.2f}%" if k in percent_keys and isinstance(v, float) else v
        for k, v in result.items()
    }

    return result, trades_df, equity_curve


def backtest_one_stock(
    stock_code: str,
    start_time: str,
    end_time: str,
    trade_func: callable | None,
    verbose: bool = False,
    compute_metrics: bool = True,
    return_payload: bool = False,
    return_status: bool = False,
    execution_policy=None,
    resolved_window: tuple[str, str, pd.Timestamp | None, pd.Timestamp | None] | None = None,
    strategy_module_name: str | None = None,
) -> Optional[Dict[str, Any]]:
    """
    单票回测

    Args:
        stock_code: 股票代码
        start_time: 回测开始日期 (YYYYMMDD)
        end_time: 回测结束日期 (YYYYMMDD)
        trade_func: 交易策略函数
        verbose: 是否打印详情
        compute_metrics: 是否计算回测指标
        return_payload: 是否返回详细数据

    Returns:
        回测结果字典或None（return_status=True 时，失败返回含 _skip_reason 的字典）
    """
    cfg = get_config()
    _ensure_strategy_ready(trade_func, strategy_module_name=strategy_module_name)
    if trade_func is None:
        strategy_module = get_strategy_module()
        resolved_trade_func = getattr(strategy_module, "trade_function", None)
        if not callable(resolved_trade_func):
            raise StrategyError(f"{stock_code}: strategy_module.trade_function 不可调用。")
        trade_func = resolved_trade_func
    spec = get_strategy_spec()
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
            )
        except Exception as e:
            raise ConfigurationError(f"{stock_code}: 计算预热交易日失败: {e}") from e

    try:
        df, t_read_sec = _read_price_df(
            stock_code=stock_code,
            start_time_read=start_time_read,
            end_time_read=end_time_read,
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

    df, t_trade_func_sec, t_state_machine_sec, t1_stats, skip_reason = _apply_trade_func_and_state_machine(
        df,
        trade_func=trade_func,
        spec=spec,
        stock_code=stock_code,
        offset_days=offset_days,
        start_eval=start_eval,
        end_eval=end_eval,
    )
    if skip_reason:
        return _skip(skip_reason)

    signal_df, signal_payload = _build_signal_payload(df, spec)
    if signal_df.empty:
        if verbose:
            log_info(f"{stock_code}: 没有交易信号,跳过回测")
        return _skip("no_signal")

    price_cols = [c for c in ["trade_date", "stock_code", "open", "close", "high", "low", "direction", "volume"] if c in df.columns]
    price_src = df
    if fast_pipeline and (not compute_metrics) and (SIGNAL_COL_DIRECTION in df.columns):
        buy_mask = (df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY).to_numpy(dtype=bool, copy=False)
        if buy_mask.any():
            first_buy_pos = int(np.argmax(buy_mask))
            if first_buy_pos > 0:
                price_src = df.iloc[first_buy_pos:]
    df_price = price_src.loc[:, price_cols]
    # _normalized_price_frame 仅在索引也满足标准化约定时再打标，
    # 否则 PriceDataCache 会跳过 reset_index，导致后续 idx/iloc 混用错误。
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
        # 非 fast_pipeline 下输出 trade_data，落盘行为仅由 fast_pipeline 控制
        build_trades_from_signals(
            df_price,
            stock_code=stock_code,
            execution_policy=execution_policy,
        )

    if compute_metrics:
        results = backtest_results(
            df_price,
            initial_capital=1,
            stock_code=None if fast_pipeline else stock_code,
        )
        results[0]['stock_code'] = stock_code
        results[0]["_t1_shift_cnt"] = int(t1_stats.get("shift", 0))
        results[0]["_t1_shift_fail_cnt"] = int(t1_stats.get("shift_fail", 0))
        if t_read_sec > 0:
            results[0]["_t_read_sec"] = float(t_read_sec)
        if t_trade_func_sec > 0:
            results[0]["_t_trade_func_sec"] = float(t_trade_func_sec)
        if t_state_machine_sec > 0:
            results[0]["_t_state_machine_sec"] = float(t_state_machine_sec)
        if warmup_shortfall_info is not None:
            results[0]["_warmup_shortfall"] = warmup_shortfall_info
        code_val = results[0].get("代码")
        if is_empty_value(code_val):
            results[0]["代码"] = stock_code

        if fast_pipeline and return_payload:
            has_buy = False
            if SIGNAL_COL_DIRECTION in signal_payload.columns:
                has_buy = bool((signal_payload[SIGNAL_COL_DIRECTION] == DIRECTION_BUY).any())
            else:
                has_buy = bool(not signal_payload.empty)
            return {
                "summary": results[0],
                "stock_code": stock_code,
                "signal_df": signal_payload,
                "price_df": df_price if has_buy else None,
            }
        return results[0]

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


def backtest_all_stocks(
    start_time: str,
    end_time: str,
    trade_func: callable,
    *,
    store: MemoryStore,
    execution_policy=None,
) -> list:
    """
    批量回测所有股票
    """
    from joblib import Parallel, delayed
    from tqdm import tqdm

    cfg = get_config()
    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    store = require_store(store, name="backtest_all_stocks")

    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    resolved_window: tuple[str, str, pd.Timestamp | None, pd.Timestamp | None] | None = None
    if offset_days > 0:
        try:
            start_time_read, end_time_read = compute_trade_date_offset(
                start_time,
                end_time,
                offset_days,
                exchange=cfg.tushare.exchange,
                cal_start=cfg.tushare.trade_cal_start,
                cal_end=cfg.tushare.trade_cal_end,
                allow_clamp=True,
                stock_code="ALL",
            )
            start_eval = pd.to_datetime(start_time, format="%Y%m%d", errors="raise").normalize()
            end_eval = pd.to_datetime(end_time, format="%Y%m%d", errors="raise").normalize()
            resolved_window = (start_time_read, end_time_read, start_eval, end_eval)
        except Exception as e:
            raise ConfigurationError(f"offset_days 总览计算失败: {e}") from e

    from data import get_all_stocks
    all_stocks = get_all_stocks()

    cond = pd.Series(True, index=all_stocks.index)
    if cfg.backtest.exclude_bj:
        cond &= ~(all_stocks['stock_code'].astype(str).str.contains('BJ', na=False))
    if cfg.backtest.exclude_st:
        cond &= ~(all_stocks['stock_name'].astype(str).str.contains('ST', na=False))
    if cfg.backtest.universe_prefixes:
        cond &= all_stocks['stock_code'].astype(str).str.startswith(cfg.backtest.universe_prefixes)
    all_stocks = all_stocks[cond]
    stock_code_list = all_stocks['stock_code'].tolist()

    compute_metrics = cfg.run.compute_metrics
    if execution_policy is None:
        execution_policy = get_execution_policy()
    n_jobs = cfg.joblib.n_jobs
    batch_size = cfg.joblib.batch_size

    joblib_backend = str(os.environ.get("JOBLIB_BACKEND", "loky") or "loky").strip().lower()
    if joblib_backend not in {"loky", "threading"}:
        joblib_backend = "loky"
    # Fast pipeline 下主要瓶颈在进程通信与数据库并发，过高并发会放大调度和IO争用。
    # 默认配置未显式覆盖 N_JOBS 时，优先采用经验上更稳的上限。
    if (
        joblib_backend == "loky"
        and fast_pipeline
        and (not compute_metrics)
        and os.environ.get("N_JOBS") is None
        and int(n_jobs) > 16
    ):
        n_jobs = 16
    log_info(
        f"开始 Joblib 回测，共 {len(stock_code_list)} 支股票... n_jobs={n_jobs} backend={joblib_backend}"
    )
    worker_trade_func = trade_func if joblib_backend != "loky" else None
    strategy_module_name = str(cfg.strategy.module)

    skip_items = []
    all_results = []
    t1_total_shift = 0
    t1_total_fail = 0
    t1_stock_cnt = 0

    def _collect_t1(summary: object) -> None:
        nonlocal t1_total_shift, t1_total_fail, t1_stock_cnt
        if not isinstance(summary, dict):
            return
        shift = int(summary.pop("_t1_shift_cnt", 0) or 0)
        fail = int(summary.pop("_t1_shift_fail_cnt", 0) or 0)
        if shift or fail:
            t1_total_shift += shift
            t1_total_fail += fail
            t1_stock_cnt += 1

    if fast_pipeline:
        store.signal_data_dict.clear()
        store.stock_data_dict.clear()

    t1_prev = os.environ.get("T1_LOG_AGG")
    offset_warn_prev = os.environ.get("OFFSET_CLAMP_LOG")
    os.environ["T1_LOG_AGG"] = "1"
    os.environ["OFFSET_CLAMP_LOG"] = "0"
    try:
        parallel_kwargs = dict(
            n_jobs=n_jobs,
            backend=joblib_backend,
            batch_size=batch_size,
            pre_dispatch="2*n_jobs",
            return_as="generator",
        )
        if joblib_backend == "loky":
            parallel_kwargs["inner_max_num_threads"] = 1

        iterable = stock_code_list if bool(cfg.run.quiet) else tqdm(stock_code_list)
        results_iter = Parallel(**parallel_kwargs)(
            delayed(backtest_one_stock)(
                code,
                start_time,
                end_time,
                worker_trade_func,
                compute_metrics=compute_metrics,
                return_payload=fast_pipeline,
                return_status=True,
                execution_policy=execution_policy,
                resolved_window=resolved_window,
                strategy_module_name=strategy_module_name,
            )
            for code in iterable
        )

        for item in results_iter:
            if isinstance(item, dict) and item.get("_skip_reason"):
                skip_items.append(item)
                continue
            if item is None:
                continue

            if fast_pipeline and isinstance(item, dict) and "summary" in item:
                summary = item["summary"]
                _collect_t1(summary)
                all_results.append(summary)
                sig = item.get("signal_df")
                if isinstance(sig, pd.DataFrame) and (not sig.empty):
                    store.signal_data_dict[item.get("stock_code") or sig["stock_code"].iloc[0]] = sig
                price_df = item.get("price_df")
                if isinstance(price_df, pd.DataFrame) and (not price_df.empty):
                    store.stock_data_dict[item.get("stock_code")] = price_df
            else:
                _collect_t1(item)
                all_results.append(item)
    finally:
        if t1_prev is None:
            os.environ.pop("T1_LOG_AGG", None)
        else:
            os.environ["T1_LOG_AGG"] = t1_prev
        if offset_warn_prev is None:
            os.environ.pop("OFFSET_CLAMP_LOG", None)
        else:
            os.environ["OFFSET_CLAMP_LOG"] = offset_warn_prev

    log_info("[OK] 批量回测完成")

    if skip_items:
        from collections import Counter

        reason_counts = Counter([s.get("_skip_reason", "unknown") for s in skip_items])
        parts = [f"{k}={v}" for k, v in sorted(reason_counts.items())]
        log_info(f"[DIAG] 跳过股票数: {len(skip_items)} ({', '.join(parts)})")

        errors = [s for s in skip_items if s.get("_skip_error")]
        if errors:
            sample = errors[:5]
            log_info("[DIAG] 读取失败样例:")
            for row in sample:
                code = row.get("stock_code")
                err = row.get("_skip_error")
                log_info(f"[DIAG] - {code}: {err}")

    if t1_total_shift or t1_total_fail:
        log_info(
            f"[T+1] 全回测汇总：顺延{t1_total_shift}次，无法顺延{t1_total_fail}次，涉及{t1_stock_cnt}只股票"
        )

    if offset_days > 0 and (not bool(cfg.run.quiet)):
        warmup_shortfalls = []
        for item in all_results:
            if isinstance(item, dict) and item.get("_warmup_shortfall"):
                warmup_shortfalls.append(item["_warmup_shortfall"])
        for item in skip_items:
            if isinstance(item, dict) and item.get("_warmup_shortfall"):
                warmup_shortfalls.append(item["_warmup_shortfall"])

        if warmup_shortfalls:
            uniq = {}
            for info in warmup_shortfalls:
                code = str(info.get("stock_code") or "")
                if not code:
                    code = f"UNKNOWN_{len(uniq)}"
                uniq[code] = info
            items = list(uniq.values())
            pre_counts = [int(i.get("pre_count", 0) or 0) for i in items]
            min_pre = min(pre_counts)
            max_pre = max(pre_counts)
            avg_pre = sum(pre_counts) / len(pre_counts)
            items_sorted = sorted(items, key=lambda x: int(x.get("pre_count", 0) or 0))
            sample = items_sorted[:5]
            log_warn(
                f"[WARN] 预热不足汇总：{len(items)}只股票 pre_count<offset_days={offset_days} "
                f"(min/mean/max={min_pre}/{avg_pre:.1f}/{max_pre})"
            )
            for info in sample:
                code = info.get("stock_code") or "UNKNOWN"
                pre_cnt = info.get("pre_count")
                start_str = info.get("actual_start") or ""
                end_str = info.get("actual_end") or ""
                range_str = f"{start_str}~{end_str}" if start_str and end_str else "UNKNOWN"
                log_warn(f"[WARN] - {code}: pre_count={pre_cnt}, range={range_str}")

    timing_stats = {
        "read": {"sum": 0.0, "cnt": 0},
        "trade_func": {"sum": 0.0, "cnt": 0},
        "state_machine": {"sum": 0.0, "cnt": 0},
    }

    def _collect_timing(summary: object) -> None:
        if not isinstance(summary, dict):
            return
        t_read = summary.get("_t_read_sec")
        if t_read is not None:
            timing_stats["read"]["sum"] += float(t_read)
            timing_stats["read"]["cnt"] += 1
        t_trade = summary.get("_t_trade_func_sec")
        if t_trade is not None:
            timing_stats["trade_func"]["sum"] += float(t_trade)
            timing_stats["trade_func"]["cnt"] += 1
        t_state = summary.get("_t_state_machine_sec")
        if t_state is not None:
            timing_stats["state_machine"]["sum"] += float(t_state)
            timing_stats["state_machine"]["cnt"] += 1

    for item in all_results:
        _collect_timing(item)
    for item in skip_items:
        _collect_timing(item)

    if any(stats["cnt"] > 0 for stats in timing_stats.values()):
        read_cnt = timing_stats["read"]["cnt"]
        trade_cnt = timing_stats["trade_func"]["cnt"]
        state_cnt = timing_stats["state_machine"]["cnt"]
        read_avg = timing_stats["read"]["sum"] / read_cnt if read_cnt else 0.0
        trade_avg = timing_stats["trade_func"]["sum"] / trade_cnt if trade_cnt else 0.0
        state_avg = timing_stats["state_machine"]["sum"] / state_cnt if state_cnt else 0.0
        log_info(
            "[PROFILE_DETAIL] per_stock_avg "
            f"read={read_avg:.4f}s(n={read_cnt}) "
            f"trade_func={trade_avg:.4f}s(n={trade_cnt}) "
            f"state_machine={state_avg:.4f}s(n={state_cnt})"
        )

    if all_results:
        df_summary = pd.DataFrame(all_results)
        if fast_pipeline:
            store.backtest_summary_df = df_summary.copy()
        elif write_outputs:
            output_root = Path(cfg.paths.signal_data).parent
            output_root.mkdir(parents=True, exist_ok=True)
            df_summary.to_csv(output_root / "backtest_summary.csv", index=False)

    return all_results
