"""
净值处理模块 - 组合净值计算
"""
from __future__ import annotations

import os
from typing import Dict, Optional

import numpy as np
import pandas as pd

from config import get_config
from core.execution_policy import ExecutionPolicy
from core import get_store, MemoryStore, get_strategy_spec, ensure_trade_date_normalized, assert_sorted_unique
from core.constants import DIRECTION_BUY, DIRECTION_SELL, SIGNAL_COL_DIRECTION, FLOAT_TOLERANCE
from core.strategy_spec import get_strategy_risk_config
from .risk_control import apply_risk_control
from .costs import apply_slippage, cost_from_config, is_cost_enabled, get_tc
from .constraints import is_no_trade_day, is_limit_locked, max_trade_qty

try:
    from numba import njit
    _NUMBA_AVAILABLE = True
except Exception:
    njit = None
    _NUMBA_AVAILABLE = False

_NET_VALUE_JIT_WARNED = False


def _default_execution_policy() -> ExecutionPolicy:
    return ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _get_risk_cfg():
    return get_strategy_risk_config()


def _slot_initial_capital(cfg) -> float:
    try:
        spec = get_strategy_spec()
        slots = int(spec.portfolio_num_j) * int(spec.portfolio_num_i)
    except Exception:
        slots = 1
    total = float(getattr(cfg.portfolio, "initial_capital", 1.0) or 1.0)
    if slots <= 0:
        slots = 1
    return total / slots


def _summarize_risk_control(name: str, df: pd.DataFrame) -> dict:
    out = {"portfolio": name}
    if "risk_state" in df.columns:
        state_counts = df["risk_state"].value_counts(dropna=False).to_dict()
        for key, val in state_counts.items():
            out[f"risk_state_{key}"] = int(val)
    if "dd_state" in df.columns:
        dd_counts = df["dd_state"].value_counts(dropna=False).to_dict()
        for key, val in dd_counts.items():
            out[f"dd_state_{key}"] = int(val)
    if "drawdown" in df.columns:
        out["max_drawdown"] = float(pd.to_numeric(df["drawdown"], errors="coerce").min())
    if "utilization_rate" in df.columns:
        out["avg_utilization"] = float(pd.to_numeric(df["utilization_rate"], errors="coerce").mean())
    return out


def _write_risk_summary(
    processed: dict[str, pd.DataFrame],
    *,
    store: MemoryStore | None = None,
    output_folder: str | None = None,
) -> None:
    if not processed:
        return
    rows = []
    for name, df in processed.items():
        if df is None or df.empty:
            continue
        rows.append(_summarize_risk_control(name, df))
    if not rows:
        return
    summary_df = pd.DataFrame(rows)
    store = store or get_store()
    cfg = get_config()
    if bool(cfg.run.fast_pipeline):
        store.risk_control_summary_df = summary_df.copy()
        print(f"[RISK_SUMMARY] stored=memory rows={len(summary_df)}")
        return
    out_dir = output_folder or str(cfg.paths.net_value_unique_date)
    os.makedirs(out_dir, exist_ok=True)
    output_path = os.path.join(out_dir, "risk_control_summary.csv")
    summary_df.to_csv(output_path, index=False)
    print(f"[RISK_SUMMARY] stored={output_path} rows={len(summary_df)}")


def _build_risk_events(name: str, df: pd.DataFrame) -> list[dict]:
    if df is None or df.empty:
        return []
    if "trade_date" in df.columns:
        dates = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
    else:
        dates = pd.Series(pd.to_datetime(df.index, errors="raise").normalize())
    util_col = None
    for col in ("final_position_ratio", "utilization_rate", "position"):
        if col in df.columns:
            util_col = col
            break
    if util_col is None:
        return []
    ratios = pd.to_numeric(df[util_col], errors="coerce").fillna(1.0).to_numpy(dtype="float64")
    active = ratios < 0.999999
    if not active.any():
        return []

    risk_state = df["risk_state"].astype(str).to_numpy() if "risk_state" in df.columns else None
    dd_state = df["dd_state"].astype(str).to_numpy() if "dd_state" in df.columns else None
    drawdown = pd.to_numeric(df["drawdown"], errors="coerce").to_numpy() if "drawdown" in df.columns else None

    rows: list[dict] = []
    start_idx = None
    for i in range(len(active)):
        if active[i] and start_idx is None:
            start_idx = i
            continue
        if (not active[i]) and (start_idx is not None):
            end_idx = i - 1
            row = {
                "portfolio": name,
                "trigger_date": dates.iloc[start_idx],
                "end_date": dates.iloc[end_idx],
                "duration_days": int(end_idx - start_idx + 1),
                "recovery_date": dates.iloc[i],
            }
            if risk_state is not None:
                row["trigger_risk_state"] = risk_state[start_idx]
            if dd_state is not None:
                row["trigger_dd_state"] = dd_state[start_idx]
            if drawdown is not None:
                row["min_drawdown"] = float(np.nanmin(drawdown[start_idx:end_idx + 1]))
            rows.append(row)
            start_idx = None

    if start_idx is not None:
        end_idx = len(active) - 1
        row = {
            "portfolio": name,
            "trigger_date": dates.iloc[start_idx],
            "end_date": dates.iloc[end_idx],
            "duration_days": int(end_idx - start_idx + 1),
            "recovery_date": None,
        }
        if risk_state is not None:
            row["trigger_risk_state"] = risk_state[start_idx]
        if dd_state is not None:
            row["trigger_dd_state"] = dd_state[start_idx]
        if drawdown is not None:
            row["min_drawdown"] = float(np.nanmin(drawdown[start_idx:end_idx + 1]))
        rows.append(row)

    return rows


def _write_risk_events(
    processed: dict[str, pd.DataFrame],
    *,
    store: MemoryStore | None = None,
    output_folder: str | None = None,
) -> None:
    if not processed:
        return
    rows: list[dict] = []
    for name, df in processed.items():
        rows.extend(_build_risk_events(name, df))
    if not rows:
        return
    events_df = pd.DataFrame(rows)
    store = store or get_store()
    cfg = get_config()
    if bool(cfg.run.fast_pipeline):
        store.risk_control_events_df = events_df.copy()
        print(f"[RISK_EVENTS] stored=memory rows={len(events_df)}")
        return
    out_dir = output_folder or str(cfg.paths.net_value_unique_date)
    os.makedirs(out_dir, exist_ok=True)
    output_path = os.path.join(out_dir, "risk_control_events.csv")
    events_df.to_csv(output_path, index=False)
    print(f"[RISK_EVENTS] stored={output_path} rows={len(events_df)}")


def add_position_and_returns(df: pd.DataFrame) -> pd.DataFrame:
    """
    计算日收益率，买入信号第二天开盘买，卖出信号第二天开盘卖
    """
    df = df.copy()
    if "trade_date" in df.columns:
        df = ensure_trade_date_normalized(df, col="trade_date")
        df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        assert_sorted_unique(df, ["trade_date"], name="net_value trade_date")
    else:
        df = df.reset_index(drop=True)
    n = len(df)

    positions = [0] * n
    is_exit_day = [False] * n
    holding = False

    for i in range(n):
        if i > 0:
            sig = df.loc[i - 1, "direction"]
            if sig == "buy":
                holding = True
            elif sig == "sell":
                if holding:
                    is_exit_day[i] = True
                holding = False
        positions[i] = int(holding)

    daily_returns = [0.0] * n
    for i in range(n):
        prev_h = positions[i - 1] if i > 0 else 0
        curr_h = positions[i]

        if curr_h == 1 and prev_h == 0:
            open_i = df.loc[i, "open"]
            close_i = df.loc[i, "close"]
            daily_returns[i] = close_i / open_i - 1 if open_i else 0.0
        elif curr_h == 1 and prev_h == 1:
            close_i = df.loc[i, "close"]
            close_prev = df.loc[i - 1, "close"]
            daily_returns[i] = close_i / close_prev - 1 if close_prev else 0.0
        elif is_exit_day[i]:
            open_i = df.loc[i, "open"]
            close_prev = df.loc[i - 1, "close"]
            daily_returns[i] = open_i / close_prev - 1 if close_prev else 0.0
        else:
            daily_returns[i] = 0.0

    df["position"] = positions
    df["daily_return"] = daily_returns
    df["net_value"] = (1 + pd.Series(daily_returns)).cumprod()

    buy_exec = pd.Series(False, index=df.index)
    sell_exec = pd.Series(False, index=df.index)
    for i in range(n):
        if i > 0:
            sig = df.loc[i - 1, "direction"]
            if sig == "buy":
                buy_exec.iloc[i] = True
            elif sig == "sell":
                sell_exec.iloc[i] = True
    df = _apply_costs_rate(df, buy_exec=buy_exec, sell_exec=sell_exec)

    return df


def _apply_costs_rate(
    df: pd.DataFrame,
    *,
    buy_exec: pd.Series,
    sell_exec: pd.Series,
) -> pd.DataFrame:
    cfg = get_config()
    tc = get_tc(cfg)
    if not is_cost_enabled(cfg):
        return df

    buy_rate = 0.0
    sell_rate = 0.0
    if bool(getattr(tc, "include_buy_commission", True)):
        buy_rate += float(getattr(tc, "commission_rate", 0.0))
    if bool(getattr(tc, "include_sell_commission", True)):
        sell_rate += float(getattr(tc, "commission_rate", 0.0))
    sell_rate += float(getattr(tc, "stamp_duty_rate", 0.0))
    slippage_rate = float(getattr(tc, "slippage_bps", 0.0)) / 10000.0
    if slippage_rate > 0:
        buy_rate += slippage_rate
        sell_rate += slippage_rate

    df["cost_rate"] = 0.0
    if buy_rate:
        df.loc[buy_exec, "cost_rate"] = df.loc[buy_exec, "cost_rate"] + buy_rate
    if sell_rate:
        df.loc[sell_exec, "cost_rate"] = df.loc[sell_exec, "cost_rate"] + sell_rate
    df["daily_return"] = df["daily_return"] - df["cost_rate"]
    df["net_value"] = (1 + df["daily_return"]).cumprod()
    return df


def add_position_and_returns_cash(
    df: pd.DataFrame,
    *,
    initial_capital: float,
    allow_intraday: bool | None = None,
    execution_policy=None,
) -> pd.DataFrame:
    """
    基于现金/持仓的净值计算（含交易成本与股数）。
    """
    cfg = get_config()
    tc = get_tc(cfg)
    df = df.copy()
    stock_code_val = None
    if "stock_code" in df.columns and not df["stock_code"].empty:
        stock_code_val = str(df["stock_code"].iloc[0]).strip()
    if "trade_date" in df.columns:
        df = ensure_trade_date_normalized(df, col="trade_date")
        df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        assert_sorted_unique(df, ["trade_date"], name="cash trade_date")
    else:
        df = df.reset_index(drop=True)

    execution_policy = execution_policy or _default_execution_policy()
    policy = execution_policy
    if allow_intraday is None:
        allow_intraday = bool(policy.allow_intraday)

    open_s = pd.to_numeric(df["open"], errors="coerce").fillna(0.0)
    close_s = pd.to_numeric(df["close"], errors="coerce").fillna(0.0)
    high_s = pd.to_numeric(df["high"], errors="coerce").fillna(0.0)
    low_s = pd.to_numeric(df["low"], errors="coerce").fillna(0.0)
    vol_s = None
    if "volume" in df.columns:
        vol_s = pd.to_numeric(df["volume"], errors="coerce").fillna(0.0)
    direction = df[SIGNAL_COL_DIRECTION].fillna("").astype(str).str.lower()
    entry = direction.shift(1).eq(DIRECTION_BUY).fillna(False).to_numpy(dtype=bool)
    if policy is not None and policy.sell_timing == "next_open":
        exit_ = direction.shift(1).eq(DIRECTION_SELL).fillna(False).to_numpy(dtype=bool)
        allow_intraday = False
    else:
        exit_ = direction.eq(DIRECTION_SELL).fillna(False).to_numpy(dtype=bool)

    lot_size = max(int(getattr(cfg.portfolio, "lot_size", 100) or 100), 1)
    cash_buffer_pct = float(getattr(cfg.portfolio, "cash_buffer_pct", 0.0) or 0.0)
    allow_partial_fill = bool(getattr(cfg.portfolio, "allow_partial_fill", True))
    cons = cfg.trade_constraints

    n = len(df)
    cash = float(initial_capital)
    shares = 0
    position = np.zeros(n, dtype=int)
    shares_arr = np.zeros(n, dtype=int)
    buy_price = np.full(n, np.nan)
    sell_price = np.full(n, np.nan)
    daily_return = np.zeros(n, dtype="float64")
    equity_arr = np.zeros(n, dtype="float64")
    cash_arr = np.zeros(n, dtype="float64")
    position_value_arr = np.zeros(n, dtype="float64")
    commission_arr = np.zeros(n, dtype="float64")
    stamp_arr = np.zeros(n, dtype="float64")
    slippage_arr = np.zeros(n, dtype="float64")
    total_cost_arr = np.zeros(n, dtype="float64")

    prev_equity = float(initial_capital)

    pending_sell = False
    prev_close_arr = close_s.shift(1).fillna(0.0).to_numpy()

    for i in range(n):
        prev_pos = 1 if shares > 0 else 0
        e = entry[i]
        x = exit_[i] or pending_sell

        buy_exec = False
        sell_exec = False
        if prev_pos == 0 and e:
            if x and (not allow_intraday):
                buy_exec = True
            else:
                buy_exec = True
                sell_exec = bool(x)
        elif prev_pos == 1 and x:
            sell_exec = True

        if buy_exec:
            open_price = float(open_s.iloc[i]) if open_s.iloc[i] else 0.0
            high_price = float(high_s.iloc[i]) if high_s.iloc[i] else 0.0
            low_price = float(low_s.iloc[i]) if low_s.iloc[i] else 0.0
            close_price = float(close_s.iloc[i]) if close_s.iloc[i] else 0.0
            volume = float(vol_s.iloc[i]) if vol_s is not None else None
            prev_close = float(prev_close_arr[i]) if prev_close_arr[i] else None
            if cons.enable_no_trade_day and is_no_trade_day(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
            ):
                buy_exec = False
            elif cons.enable_limit and is_limit_locked(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                prev_close=prev_close,
                limit_up_pct=cons.limit_up_pct,
                limit_down_pct=cons.limit_down_pct,
                side="buy",
                stock_code=stock_code_val,
            ):
                buy_exec = False

        if buy_exec:
            open_price = float(open_s.iloc[i]) if open_s.iloc[i] else 0.0
            exec_price = apply_slippage(open_price, "buy", tc.slippage_bps if is_cost_enabled(cfg) else 0.0)
            equity_est = cash + shares * float(close_s.iloc[i])
            max_gross = float(getattr(cfg.portfolio, "max_gross_exposure", 1.0) or 1.0)
            target_total = equity_est * max_gross
            invested = shares * float(close_s.iloc[i])
            remaining_target = max(target_total - invested, 0.0)
            budget = min(cash * (1 - cash_buffer_pct), remaining_target)
            if budget > 0 and exec_price > 0:
                qty = int(budget // exec_price)
                qty = (qty // lot_size) * lot_size
            else:
                qty = 0
            if cons.enable_volume_limit and vol_s is not None:
                max_qty = max_trade_qty(
                    volume=float(vol_s.iloc[i]),
                    participation_rate=float(cons.max_participation_rate),
                    lot_size=lot_size,
                )
                if max_qty > 0:
                    qty = min(qty, max_qty)

            if qty > 0:
                notional = qty * exec_price
                slippage_cost = max(exec_price - open_price, 0.0) * qty
                commission = 0.0
                stamp_tax = 0.0
                total_cost = slippage_cost
                if is_cost_enabled(cfg):
                    breakdown = cost_from_config(cfg, side="buy", notional=notional, slippage_cost=slippage_cost)
                    commission = breakdown.commission
                    stamp_tax = breakdown.stamp_tax
                    slippage_cost = breakdown.slippage_cost
                    total_cost = breakdown.total
                needed = notional + total_cost

                if needed > cash and allow_partial_fill:
                    affordable = max(cash - total_cost, 0.0)
                    qty = int(affordable // exec_price)
                    qty = (qty // lot_size) * lot_size
                    if qty > 0:
                        notional = qty * exec_price
                        slippage_cost = max(exec_price - open_price, 0.0) * qty
                        commission = 0.0
                        stamp_tax = 0.0
                        total_cost = slippage_cost
                        if is_cost_enabled(cfg):
                            breakdown = cost_from_config(cfg, side="buy", notional=notional, slippage_cost=slippage_cost)
                            commission = breakdown.commission
                            stamp_tax = breakdown.stamp_tax
                            slippage_cost = breakdown.slippage_cost
                            total_cost = breakdown.total
                        needed = notional + total_cost
                    else:
                        needed = 0.0
                if needed > 0 and needed <= cash and qty > 0:
                    cash -= needed
                    shares += qty
                    buy_price[i] = exec_price
                    commission_arr[i] = commission
                    stamp_arr[i] = stamp_tax
                    slippage_arr[i] = slippage_cost
                    total_cost_arr[i] = total_cost

        if sell_exec and shares > 0:
            open_price = float(open_s.iloc[i]) if open_s.iloc[i] else 0.0
            high_price = float(high_s.iloc[i]) if high_s.iloc[i] else 0.0
            low_price = float(low_s.iloc[i]) if low_s.iloc[i] else 0.0
            close_price = float(close_s.iloc[i]) if close_s.iloc[i] else 0.0
            volume = float(vol_s.iloc[i]) if vol_s is not None else None
            prev_close = float(prev_close_arr[i]) if prev_close_arr[i] else None
            if cons.enable_no_trade_day and is_no_trade_day(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
            ):
                sell_exec = False
                pending_sell = True
            elif cons.enable_limit and is_limit_locked(
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                prev_close=prev_close,
                limit_up_pct=cons.limit_up_pct,
                limit_down_pct=cons.limit_down_pct,
                side="sell",
                stock_code=stock_code_val,
            ):
                sell_exec = False
                pending_sell = True

        if sell_exec and shares > 0:
            exit_price_raw = float(close_s.iloc[i]) if close_s.iloc[i] else 0.0
            exec_price = apply_slippage(exit_price_raw, "sell", tc.slippage_bps if is_cost_enabled(cfg) else 0.0)
            qty_to_sell = shares
            if cons.enable_volume_limit and vol_s is not None:
                max_qty = max_trade_qty(
                    volume=float(vol_s.iloc[i]),
                    participation_rate=float(cons.max_participation_rate),
                    lot_size=lot_size,
                )
                if max_qty > 0:
                    qty_to_sell = min(qty_to_sell, max_qty)
                else:
                    qty_to_sell = 0
            if qty_to_sell <= 0:
                pending_sell = True
                sell_exec = False
            if sell_exec:
                notional = qty_to_sell * exec_price
            slippage_cost = max(exit_price_raw - exec_price, 0.0) * qty_to_sell
            commission = 0.0
            stamp_tax = 0.0
            total_cost = slippage_cost
            if is_cost_enabled(cfg):
                breakdown = cost_from_config(cfg, side="sell", notional=notional, slippage_cost=slippage_cost)
                commission = breakdown.commission
                stamp_tax = breakdown.stamp_tax
                slippage_cost = breakdown.slippage_cost
                total_cost = breakdown.total
            cash += notional - total_cost
            sell_price[i] = exec_price
            commission_arr[i] = commission
            stamp_arr[i] = stamp_tax
            slippage_arr[i] = slippage_cost
            total_cost_arr[i] = total_cost
            shares -= qty_to_sell
            pending_sell = shares > 0

        position_value = shares * float(close_s.iloc[i])
        equity = cash + position_value
        equity_arr[i] = equity
        cash_arr[i] = cash
        position_value_arr[i] = position_value
        position[i] = 1 if shares > 0 else 0
        shares_arr[i] = shares
        if i == 0:
            daily_return[i] = 0.0
        else:
            daily_return[i] = equity / prev_equity - 1 if prev_equity else 0.0
        prev_equity = equity

    df["position"] = position
    df["shares"] = shares_arr
    df["buy_price"] = buy_price
    df["sell_price"] = sell_price
    df["cash"] = cash_arr
    df["position_value_abs"] = position_value_arr
    df["position_value"] = position_value_arr / float(initial_capital)
    df["equity"] = equity_arr
    df["daily_return"] = daily_return
    df["net_value"] = equity_arr / float(initial_capital)
    df["utilization_rate"] = np.where(equity_arr != 0, position_value_arr / equity_arr, 0.0)
    df["commission"] = commission_arr
    df["stamp_tax"] = stamp_arr
    df["slippage_cost"] = slippage_arr
    df["total_cost"] = total_cost_arr
    fmt_pct = lambda x: f"{x * 100:.2f}%" if pd.notna(x) else np.nan
    df["daily_return_pct"] = df["daily_return"].apply(fmt_pct)
    return df


if _NUMBA_AVAILABLE:

    @njit(cache=True)
    def _calc_position_returns_close_jit(open_arr, close_arr, entry_arr, exit_arr, allow_intraday):
        n = len(open_arr)
        positions = np.zeros(n, dtype=np.int8)
        buy_price = np.empty(n, dtype=np.float64)
        sell_price = np.empty(n, dtype=np.float64)
        daily_return = np.zeros(n, dtype=np.float64)
        trade_return = np.empty(n, dtype=np.float64)
        net_value = np.empty(n, dtype=np.float64)

        buy_price.fill(np.nan)
        sell_price.fill(np.nan)
        trade_return.fill(np.nan)

        prev_pos = 0
        last_entry = np.nan
        net = 1.0

        for i in range(n):
            e = entry_arr[i]
            x = exit_arr[i]

            curr = prev_pos
            if prev_pos == 0 and e:
                if x and (not allow_intraday):
                    curr = 1
                else:
                    curr = 0 if x else 1
            elif prev_pos == 1 and x:
                curr = 0

            positions[i] = curr

            buy_exec = (prev_pos == 0) and e
            if allow_intraday:
                sell_exec = ((prev_pos == 1) and x) or ((prev_pos == 0) and e and x)
            else:
                sell_exec = (prev_pos == 1) and x

            if buy_exec:
                buy_price[i] = open_arr[i]
                last_entry = open_arr[i]
            if sell_exec:
                sell_price[i] = close_arr[i]

            dr = 0.0
            if buy_exec:
                o = open_arr[i]
                if o != 0:
                    dr = close_arr[i] / o - 1.0
            elif prev_pos == 1:
                if i > 0:
                    c_prev = close_arr[i - 1]
                    if c_prev != 0:
                        dr = close_arr[i] / c_prev - 1.0

            daily_return[i] = dr
            net = net * (1.0 + dr)
            net_value[i] = net

            if sell_exec:
                if (not np.isnan(last_entry)) and last_entry != 0:
                    trade_return[i] = sell_price[i] / last_entry - 1.0
                else:
                    trade_return[i] = 0.0

            prev_pos = curr

        return positions, buy_price, sell_price, daily_return, trade_return, net_value

else:

    def _calc_position_returns_close_jit(open_arr, close_arr, entry_arr, exit_arr):
        raise RuntimeError("numba not available")


def add_position_and_returns_close_jit(df: pd.DataFrame, *, allow_intraday: bool = False) -> pd.DataFrame:
    """
    add_position_and_returns_close 的 numba 版本（需要 numba）。
    """
    if not _NUMBA_AVAILABLE:
        raise RuntimeError("numba not available")

    df = df.copy()
    if "trade_date" in df.columns:
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
        if df["trade_date"].isna().any():
            bad = df.loc[df["trade_date"].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"trade_date 存在 NaT（示例：{bad}）")
    else:
        df = df.reset_index(drop=True)

    n = len(df)
    direction = df["direction"].to_numpy()
    entry = np.zeros(n, dtype=np.bool_)
    exit_ = np.zeros(n, dtype=np.bool_)

    for i in range(n):
        exit_[i] = direction[i] == DIRECTION_SELL
        if i > 0:
            entry[i] = direction[i - 1] == DIRECTION_BUY

    open_arr = pd.to_numeric(df["open"], errors="raise").to_numpy(dtype="float64", copy=False)
    close_arr = pd.to_numeric(df["close"], errors="raise").to_numpy(dtype="float64", copy=False)

    positions, buy_price, sell_price, daily_return, trade_return, net_value = _calc_position_returns_close_jit(
        open_arr, close_arr, entry, exit_, bool(allow_intraday)
    )

    df["position"] = positions
    df["buy_price"] = buy_price
    df["sell_price"] = sell_price
    df["daily_return"] = daily_return
    df["net_value"] = net_value
    df["trade_return"] = trade_return

    fmt_pct = lambda x: f"{x * 100:.2f}%" if pd.notna(x) else np.nan
    df["daily_return_pct"] = df["daily_return"].apply(fmt_pct)
    df["trade_return_pct"] = df["trade_return"].apply(fmt_pct)
    return df


def add_position_and_returns_close_auto(
    df: pd.DataFrame,
    *,
    execution_policy=None,
) -> pd.DataFrame:
    """
    根据配置选择 numba / 纯 Python 版本。
    """
    global _NET_VALUE_JIT_WARNED
    cfg = get_config()
    use_jit = bool(cfg.performance.net_value_jit)
    policy = execution_policy or _default_execution_policy()

    allow_intraday = bool(getattr(policy, "allow_intraday", False))
    if policy.sell_timing == "next_open":
        return add_position_and_returns(df)

    if is_cost_enabled(cfg):
        return add_position_and_returns_close(
            df,
            allow_intraday=allow_intraday,
            execution_policy=policy,
        )

    if use_jit and _NUMBA_AVAILABLE:
        try:
            return add_position_and_returns_close_jit(df, allow_intraday=allow_intraday)
        except Exception as e:
            if not _NET_VALUE_JIT_WARNED:
                print(f"add_position_and_returns_close_jit 失败，已回退到纯 Python：{e}")
                _NET_VALUE_JIT_WARNED = True
    elif use_jit and (not _NUMBA_AVAILABLE):
        if not _NET_VALUE_JIT_WARNED:
            print("NET_VALUE_JIT=1 但未安装 numba，已回退到纯 Python。")
            _NET_VALUE_JIT_WARNED = True

    return add_position_and_returns_close(df, allow_intraday=allow_intraday)


def add_position_and_returns_close(
    df: pd.DataFrame,
    *,
    allow_intraday: bool | None = None,
    execution_policy=None,
) -> pd.DataFrame:
    """
    计算日收益率：
    - 买入信号第二天开盘买
    - 卖出信号当日收盘卖
    """
    df = df.copy()
    if "trade_date" in df.columns:
        df = ensure_trade_date_normalized(df, col="trade_date")
        df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        assert_sorted_unique(df, ["trade_date"], name="net_value trade_date")
    else:
        df = df.reset_index(drop=True)
    execution_policy = execution_policy or _default_execution_policy()
    if allow_intraday is None:
        allow_intraday = bool(execution_policy.allow_intraday)
    n = len(df)

    df["entry"] = (df[SIGNAL_COL_DIRECTION].shift(1) == DIRECTION_BUY)
    df["exit"] = (df[SIGNAL_COL_DIRECTION] == DIRECTION_SELL)

    entry = df["entry"].fillna(False).astype(bool)
    exit_ = df["exit"].fillna(False).astype(bool)

    positions = []
    prev = 0
    for e, x in zip(entry.to_numpy(dtype=bool), exit_.to_numpy(dtype=bool)):
        if prev == 0 and e:
            if x and (not allow_intraday):
                curr = 1
            else:
                curr = 0 if x else 1
        elif prev == 1 and x:
            curr = 0
        else:
            curr = prev
        positions.append(curr)
        prev = curr
    df["position"] = pd.Series(positions, index=df.index, dtype=int)
    prev_pos = df["position"].shift(1).fillna(0).astype(int)

    buy_exec = (prev_pos == 0) & (df["entry"])
    if allow_intraday:
        sell_exec = ((prev_pos == 1) & (df["exit"])) | ((prev_pos == 0) & df["entry"] & df["exit"])
    else:
        sell_exec = (prev_pos == 1) & (df["exit"])

    df["buy_price"] = df["open"].where(buy_exec, np.nan)
    df["sell_price"] = df["close"].where(sell_exec, np.nan)

    daily_return = pd.Series(0.0, index=df.index)
    open_price = df["open"]
    close_price = df["close"]
    prev_close = df["close"].shift(1)

    if allow_intraday:
        mask_intraday = (prev_pos == 0) & df["entry"] & df["exit"]
        mask_open_only = (prev_pos == 0) & df["entry"] & (~df["exit"])
    else:
        mask_intraday = pd.Series(False, index=df.index)
        mask_open_only = (prev_pos == 0) & df["entry"]
    mask_hold = (prev_pos == 1) & (~df["exit"])
    mask_close = (prev_pos == 1) & df["exit"]

    oc_return = (close_price / open_price - 1).where(open_price.abs() > FLOAT_TOLERANCE, 0.0)
    daily_return.loc[mask_open_only] = oc_return.loc[mask_open_only]
    daily_return.loc[mask_intraday] = oc_return.loc[mask_intraday]

    cc_return = (close_price / prev_close - 1).where(prev_close.abs() > FLOAT_TOLERANCE, 0.0)
    hold_or_close = mask_hold | mask_close
    daily_return.loc[hold_or_close] = cc_return.loc[hold_or_close]

    df["daily_return"] = daily_return
    df["net_value"] = (1 + df["daily_return"]).cumprod()

    entry_price = df["open"].where(buy_exec, np.nan)
    entry_price_ffill = entry_price.ffill()

    trade_return = pd.Series(np.nan, index=df.index, dtype="float64")
    valid_entry = entry_price_ffill.notna() & (entry_price_ffill.abs() > FLOAT_TOLERANCE)
    mask_sell_valid = sell_exec & valid_entry
    trade_return.loc[mask_sell_valid] = df.loc[mask_sell_valid, "sell_price"] / entry_price_ffill.loc[mask_sell_valid] - 1
    trade_return.loc[sell_exec & (~valid_entry)] = 0.0
    df["trade_return"] = trade_return

    fmt_pct = lambda x: f"{x * 100:.2f}%" if pd.notna(x) else np.nan
    df["daily_return_pct"] = df["daily_return"].apply(fmt_pct)
    df["trade_return_pct"] = df["trade_return"].apply(fmt_pct)

    df = _apply_costs_rate(df, buy_exec=buy_exec, sell_exec=sell_exec)

    df.drop(columns=["entry", "exit"], inplace=True)
    return df


def merge_net_value_by_trade_date(*, store: MemoryStore | None = None) -> pd.DataFrame:
    cfg = get_config()
    store = store or get_store()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    input_folder = str(cfg.paths.return_date_with_returns)
    output_folder = str(cfg.paths.net_value_unique_date)
    if not fast_pipeline:
        os.makedirs(output_folder, exist_ok=True)

    dfs = []
    pos_frames = []

    if fast_pipeline:
        items = [
            (name, store.return_date_with_returns_dict.get(name))
            for name in sorted(store.return_date_with_returns_dict.keys(), key=str.casefold)
        ]
        if not items:
            raise FileNotFoundError("fast_pipeline=1 但 return_date_with_returns_dict 为空。")
    else:
        items = []
        for file in sorted(os.listdir(input_folder), key=str.casefold):
            if not file.lower().endswith((".csv", ".xls", ".xlsx")):
                continue
            input_path = os.path.join(input_folder, file)
            filename, _ = os.path.splitext(file)
            items.append((filename, input_path))

        if not items:
            raise FileNotFoundError(f"return_date_with_returns 下未找到任何净值文件：{input_folder}")

    for name, source in items:
        if fast_pipeline:
            df = source
        else:
            input_path = source
            ext = os.path.splitext(input_path)[1].lower()
            if ext == ".csv":
                df = pd.read_csv(input_path)
            else:
                df = pd.read_excel(input_path)

        if df is None or df.empty:
            raise ValueError(f"净值数据为空：{name}")

        missing_cols = {"trade_date", "net_value"} - set(df.columns)
        if missing_cols:
            raise KeyError(f"净值数据缺少列 {sorted(missing_cols)}：{name}")

        util_col = None
        for col in ("final_position_ratio", "utilization_rate", "position"):
            if col in df.columns:
                util_col = col
                break

        use_cols = ["trade_date", "net_value"]
        if util_col is not None and util_col not in use_cols:
            use_cols.append(util_col)

        df = df.loc[:, use_cols].copy()
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
        if df["trade_date"].isna().any():
            raise ValueError(f"净值数据存在无法解析的 trade_date：{name}")

        df["net_value"] = pd.to_numeric(df["net_value"], errors="raise")
        if df["net_value"].isna().any():
            raise ValueError(f"净值数据存在无法解析的 net_value：{name}")

        if util_col is None:
            df["utilization_rate"] = 0.0
        else:
            df["utilization_rate"] = pd.to_numeric(df[util_col], errors="coerce").fillna(0.0)

        df = df.sort_values("trade_date", kind="mergesort").drop_duplicates(subset=["trade_date"], keep="last")
        df = df.set_index("trade_date")
        df["position_value"] = df["net_value"] * df["utilization_rate"]

        net_df = df.loc[:, ["net_value"]].rename(columns={"net_value": f"{name}_net_value"})
        pos_df = df.loc[:, ["position_value"]].rename(columns={"position_value": f"{name}_position_value"})

        dfs.append(net_df)
        pos_frames.append(pos_df)

    merged_df = pd.concat(dfs, axis=1, sort=True)
    merged_df = merged_df.sort_index()

    value_cols = list(merged_df.columns)
    merged_df[value_cols] = merged_df[value_cols].apply(pd.to_numeric, errors="raise")
    merged_df[value_cols] = merged_df[value_cols].ffill()
    merged_df["sum_net_value"] = merged_df[value_cols].mean(axis=1, skipna=True)

    if pos_frames:
        pos_df = pd.concat(pos_frames, axis=1, sort=True).sort_index()
        pos_cols = list(pos_df.columns)
        pos_df[pos_cols] = pos_df[pos_cols].apply(pd.to_numeric, errors="coerce")
        pos_df = pos_df.reindex(merged_df.index).ffill()
        sum_nv = merged_df[value_cols].sum(axis=1, skipna=True)
        sum_pos = pos_df[pos_cols].sum(axis=1, skipna=True)
        ratio = sum_pos / sum_nv.replace(0, np.nan)
        utilization_rate = ratio.fillna(0.0).to_numpy()
        position_value = (sum_pos / len(pos_cols)).to_numpy()
        merged_df["utilization_rate"] = utilization_rate
        merged_df["position_value"] = position_value

    out = merged_df.reset_index().rename(columns={"index": "trade_date"})
    store.merged_net_value_df = out.copy()

    if fast_pipeline:
        print("已完成净值合并（fast_pipeline=1：输出写入内存 merged_net_value_df）")
        return out

    output_path = os.path.join(output_folder, "merged_net_value_with_sum.csv")
    out.to_csv(output_path, index=False)
    print(f"已成功保存合并文件到: {output_path}")
    return out


def merge_net_value_from_trading_dfs(
    trading_dfs: Dict[str, pd.DataFrame],
    *,
    output_folder: Optional[str] = None,
    write_file: bool = True,
    store: MemoryStore | None = None,
    execution_policy=None,
) -> pd.DataFrame:
    execution_policy = execution_policy or _default_execution_policy()
    if not trading_dfs:
        raise ValueError("trading_dfs 为空，无法合并净值。")

    cfg = get_config()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    store = store or get_store()
    risk_cfg = _get_risk_cfg()

    processed = {}
    for name, df in trading_dfs.items():
        if df is None or df.empty:
            raise ValueError(f"{name}: trading_df 为空，无法计算净值。")
        if str(getattr(cfg.portfolio, "engine", "legacy")).lower() == "slot":
            processed_df = add_position_and_returns_cash(
                df,
                initial_capital=_slot_initial_capital(cfg),
                execution_policy=execution_policy,
            )
        else:
            processed_df = add_position_and_returns_close_auto(df, execution_policy=execution_policy)
        if risk_cfg.enabled:
            processed_df = apply_risk_control(
                processed_df,
                allow_intraday=bool(execution_policy.allow_intraday),
                enable_nv=risk_cfg.enable_nv,
                enable_dd=risk_cfg.enable_dd,
                warn_dd=risk_cfg.warn_dd,
                danger_dd=risk_cfg.danger_dd,
                lock_dd=risk_cfg.lock_dd,
                nv_warn=risk_cfg.nv_warn,
                nv_danger=risk_cfg.nv_danger,
                nv_clear=risk_cfg.nv_clear,
                nv_ratios=risk_cfg.nv_ratios,
                dd_ratios=risk_cfg.dd_ratios,
            )
        processed[name] = processed_df

    if risk_cfg.enabled:
        _write_risk_summary(processed, store=store, output_folder=output_folder)
        _write_risk_events(processed, store=store, output_folder=output_folder)

    if not processed:
        raise ValueError("processed 为空，无法合并净值。")

    if fast_pipeline:
        store.return_date_with_returns_dict.clear()
        store.return_date_with_returns_dict.update({k: v.copy() for k, v in processed.items()})

    dfs = []
    pos_frames = []
    for name, df in processed.items():
        if df is None or df.empty:
            raise ValueError(f"{name}: processed df 为空。")
        if "trade_date" not in df.columns or "net_value" not in df.columns:
            raise KeyError(f"{name}: 缺少 trade_date/net_value 列，无法合并净值。")

        util_col = None
        for col in ("final_position_ratio", "utilization_rate", "position"):
            if col in df.columns:
                util_col = col
                break

        use_cols = ["trade_date", "net_value"]
        if util_col is not None and util_col not in use_cols:
            use_cols.append(util_col)

        temp = df.loc[:, use_cols].copy()
        temp = ensure_trade_date_normalized(temp, col="trade_date")
        temp = temp.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        dup_mask = temp.duplicated(subset=["trade_date"])
        if dup_mask.any():
            dup_cnt = int(dup_mask.sum())
            sample = temp.loc[dup_mask, ["trade_date"]].head(5).to_dict(orient="records")
            print(f"[WARN] {name}: trade_date duplicates {dup_cnt}, sample={sample}; keeping last per date.")
            temp = temp.drop_duplicates(subset=["trade_date"], keep="last").reset_index(drop=True)
        assert_sorted_unique(temp, ["trade_date"], name=f"{name} trade_date")
        temp["net_value"] = pd.to_numeric(temp["net_value"], errors="raise")
        temp = temp.drop_duplicates(subset=["trade_date"], keep="last")
        temp = temp.set_index("trade_date")
        if util_col is None:
            temp["utilization_rate"] = 0.0
        else:
            temp["utilization_rate"] = pd.to_numeric(temp[util_col], errors="coerce").fillna(0.0)
        temp["position_value"] = temp["net_value"] * temp["utilization_rate"]

        net_df = temp.loc[:, ["net_value"]].rename(columns={"net_value": f"{name}_with_returns_net_value"})
        pos_df = temp.loc[:, ["position_value"]].rename(columns={"position_value": f"{name}_position_value"})
        dfs.append(net_df)
        pos_frames.append(pos_df)

    if not dfs:
        raise ValueError("dfs 为空，无法合并净值。")

    merged = pd.concat(dfs, axis=1, sort=True).sort_index()
    value_cols = list(merged.columns)
    merged[value_cols] = merged[value_cols].apply(pd.to_numeric, errors="raise").ffill()
    merged["sum_net_value"] = merged[value_cols].mean(axis=1, skipna=True)

    if pos_frames:
        pos_df = pd.concat(pos_frames, axis=1, sort=True).sort_index()
        pos_cols = list(pos_df.columns)
        pos_df[pos_cols] = pos_df[pos_cols].apply(pd.to_numeric, errors="coerce")
        pos_df = pos_df.reindex(merged.index).ffill()
        sum_nv = merged[value_cols].sum(axis=1, skipna=True)
        sum_pos = pos_df[pos_cols].sum(axis=1, skipna=True)
        ratio = sum_pos / sum_nv.replace(0, np.nan)
        merged["utilization_rate"] = ratio.fillna(0.0).to_numpy()
        merged["position_value"] = (sum_pos / len(pos_cols)).to_numpy()

    out = merged.reset_index().rename(columns={"index": "trade_date"})

    store.merged_net_value_df = out.copy()

    if write_file and (not fast_pipeline):
        out_dir = output_folder or str(cfg.paths.net_value_unique_date)
        os.makedirs(out_dir, exist_ok=True)
        output_path = os.path.join(out_dir, "merged_net_value_with_sum.csv")
        out.to_csv(output_path, index=False)
        print(f"已成功保存合并文件到: {output_path}")
    elif fast_pipeline:
        print("已完成净值合并（fast_pipeline=1：输出写入内存 merged_net_value_df）")

    return out


def plot_net_value(df, win_rates=None):
    import pandas as pd
    from plotly.subplots import make_subplots
    import plotly.graph_objects as go

    df = df.copy()
    df["trade_date_str"] = pd.to_datetime(df["trade_date"]).dt.strftime("%y-%m-%d")

    if "utilization_rate" in df.columns and df["utilization_rate"].max() > 1:
        df["utilization_rate"] = df["utilization_rate"] / 100.0

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        row_heights=[0.7, 0.3],
        vertical_spacing=0.05,
        specs=[[{}], [{"secondary_y": True}]],
        subplot_titles=("净值走势图", "仓位/市值"),
    )

    for col in df.columns:
        if col not in ("trade_date", "trade_date_str", "utilization_rate", "position_value"):
            if isinstance(win_rates, dict) and "日胜率" in win_rates:
                legend_name = col
            else:
                if isinstance(win_rates, dict) and col in win_rates:
                    raw = win_rates[col]
                    rate = raw * 100 if raw <= 1 else raw
                    legend_name = f"{col} | 胜率 {rate:.1f}%"
                else:
                    legend_name = col

            fig.add_trace(
                go.Scatter(
                    x=df["trade_date_str"],
                    y=df[col],
                    mode="lines",
                    name=legend_name,
                ),
                row=1,
                col=1,
            )

    if "position_value" in df.columns:
        fig.add_trace(
            go.Bar(
                x=df["trade_date_str"],
                y=df["position_value"],
                name="真实市值",
                opacity=0.6,
            ),
            row=2,
            col=1,
            secondary_y=False,
        )
        if "utilization_rate" in df.columns:
            fig.add_trace(
                go.Scatter(
                    x=df["trade_date_str"],
                    y=df["utilization_rate"],
                    mode="lines",
                    name="资金利用率",
                ),
                row=2,
                col=1,
                secondary_y=True,
            )
    elif "utilization_rate" in df.columns:
        fig.add_trace(
            go.Bar(
                x=df["trade_date_str"],
                y=df["utilization_rate"],
                name="资金利用率",
                opacity=0.6,
            ),
            row=2,
            col=1,
            secondary_y=False,
        )

    main_title = "净值与资金利用率"
    subtitle = ""
    if isinstance(win_rates, dict):
        if "日胜率" in win_rates:
            parts = []
            for key in ("日胜率", "周胜率", "月胜率", "最大回撤"):
                if key in win_rates:
                    parts.append(f"{key}: {win_rates[key]:.2f}%")
            subtitle = " | ".join(parts)
        else:
            parts = []
            for k, raw in win_rates.items():
                rate = raw * 100 if raw <= 1 else raw
                parts.append(f"{k}: {rate:.1f}%")
            subtitle = " | ".join(parts)

    title_text = f"{main_title}<br><sup>{subtitle}</sup>" if subtitle else main_title

    fig.update_layout(
        title=dict(text=title_text, x=0.5),
        template="plotly",
        hovermode="x unified",
        showlegend=True,
    )

    n = len(df)
    step = max(1, n // 10)
    tickvals = df["trade_date_str"].iloc[::step].tolist()

    fig.update_xaxes(
        title_text="日期",
        type="category",
        tickmode="array",
        tickvals=tickvals,
    )

    fig.update_yaxes(title_text="净值", row=1, col=1)
    fig.update_yaxes(title_text="市值", row=2, col=1, secondary_y=False)
    fig.update_yaxes(title_text="资金利用率", tickformat=".0%", row=2, col=1, secondary_y=True)

    fig.show()


def save_net_value_date(*, store: MemoryStore | None = None, execution_policy=None):
    execution_policy = execution_policy or _default_execution_policy()
    print("开始处理组合净值...")
    cfg = get_config()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    store = store or get_store()
    risk_cfg = _get_risk_cfg()
    input_folder = str(cfg.paths.return_date)
    output_folder = str(cfg.paths.return_date_with_returns)

    if fast_pipeline:
        processed_summary = {}
        store.return_date_with_returns_dict.clear()
        for name in sorted(store.return_date_dict.keys(), key=str.casefold):
            df = store.return_date_dict.get(name)
            if df is None or df.empty:
                raise ValueError(f"{name}: return_date 为空，无法计算净值。")
            if str(getattr(cfg.portfolio, "engine", "legacy")).lower() == "slot":
                processed = add_position_and_returns_cash(
                    df,
                    initial_capital=_slot_initial_capital(cfg),
                    execution_policy=execution_policy,
                )
            else:
                processed = add_position_and_returns_close_auto(df, execution_policy=execution_policy)
            if risk_cfg.enabled:
                processed = apply_risk_control(
                    processed,
                    allow_intraday=bool(execution_policy.allow_intraday),
                    enable_nv=risk_cfg.enable_nv,
                    enable_dd=risk_cfg.enable_dd,
                    warn_dd=risk_cfg.warn_dd,
                    danger_dd=risk_cfg.danger_dd,
                    lock_dd=risk_cfg.lock_dd,
                    nv_warn=risk_cfg.nv_warn,
                    nv_danger=risk_cfg.nv_danger,
                    nv_clear=risk_cfg.nv_clear,
                    nv_ratios=risk_cfg.nv_ratios,
                    dd_ratios=risk_cfg.dd_ratios,
                )
                processed_summary[name] = processed
            store.return_date_with_returns_dict[name] = processed
        if risk_cfg.enabled:
            _write_risk_summary(processed_summary, store=store, output_folder=output_folder)
            _write_risk_events(processed_summary, store=store, output_folder=output_folder)
        print("计算最终净值（fast_pipeline=1：输出写入内存）")
        merge_net_value_by_trade_date(store=store)
        print("净值数据处理完成（已写入 merged_net_value_df）")
        return

    os.makedirs(output_folder, exist_ok=True)

    processed_summary = {}
    for file in sorted(os.listdir(input_folder), key=str.casefold):
        if file.lower().endswith((".csv", ".xls", ".xlsx")):
            input_path = os.path.join(input_folder, file)

            filename, ext = os.path.splitext(file)
            output_filename = f"{filename}_with_returns.csv"
            output_path = os.path.join(output_folder, output_filename)

            if ext.lower() == ".csv":
                df = pd.read_csv(input_path)
            else:
                df = pd.read_excel(input_path)
            if str(getattr(cfg.portfolio, "engine", "legacy")).lower() == "slot":
                df_processed = add_position_and_returns_cash(
                    df,
                    initial_capital=_slot_initial_capital(cfg),
                    execution_policy=execution_policy,
                )
            else:
                df_processed = add_position_and_returns_close_auto(df, execution_policy=execution_policy)
            if risk_cfg.enabled:
                df_processed = apply_risk_control(
                    df_processed,
                    allow_intraday=bool(execution_policy.allow_intraday),
                    enable_nv=risk_cfg.enable_nv,
                    enable_dd=risk_cfg.enable_dd,
                    warn_dd=risk_cfg.warn_dd,
                    danger_dd=risk_cfg.danger_dd,
                    lock_dd=risk_cfg.lock_dd,
                    nv_warn=risk_cfg.nv_warn,
                    nv_danger=risk_cfg.nv_danger,
                    nv_clear=risk_cfg.nv_clear,
                    nv_ratios=risk_cfg.nv_ratios,
                    dd_ratios=risk_cfg.dd_ratios,
                )
                processed_summary[filename] = df_processed
            df_processed.to_csv(output_path, index=False)
            print(f"处理完成：{file}")
    if risk_cfg.enabled:
        _write_risk_summary(processed_summary, store=store, output_folder=output_folder)
        _write_risk_events(processed_summary, store=store, output_folder=output_folder)
    print("计算最终净值")
    merge_net_value_by_trade_date(store=store)
    print("净值数据处理完成")
