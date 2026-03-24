"""
Single-stock backtest runner extracted from backtest.engine.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Dict, Optional

import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    SIGNAL_COL_DIRECTION,
)
from core.exceptions import ConfigurationError, StrategyError
from core.logging_utils import log_info, log_warn
from core.pipeline_io import is_fast_pipeline, should_write_outputs
from core.normalizers import is_empty_value
from core.strategy_runtime import resolve_trade_callable

from .engine_metrics import backtest_results, build_trades_from_signals
from .engine_helpers import (
    _apply_trade_func_and_state_machine,
    _build_signal_payload,
    _check_trade_calendar,
    _collect_warmup_shortfall,
    _ensure_strategy_ready,
    _is_expected_missing_data_error,
    _read_price_df,
    _resolve_trade_window,
    _write_signal_and_price_outputs,
)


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
