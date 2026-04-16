from __future__ import annotations

from enum import Enum, auto

import numpy as np
import pandas as pd
from core.constants import DIRECTION_BUY, DIRECTION_SELL, COL_TRADE_DATE, SIGNAL_COL_DIRECTION
from core.exceptions import DataValidationError
from core.normalizers import normalize_direction_series


class RiskState(Enum):
    """净值风控 FSM 状态。"""

    NORMAL = auto()
    REDUCE_80 = auto()
    REDUCE_50 = auto()
    CLEAR = auto()


class DrawdownState(Enum):
    """回撤风控 FSM 状态。"""

    NORMAL = auto()
    WARNING = auto()
    DANGER = auto()
    LOCK = auto()

_NV_RATIO_DEFAULT = (1.0, 0.8, 0.5, 0.3)
_DD_RATIO_DEFAULT = (1.0, 0.8, 0.5, 0.3)
_NV_THRESH_DEFAULT = (0.9, 0.8, 0.5)


def _nv_state_from_equity(
    equity: float,
    warn_nv: float,
    danger_nv: float,
    clear_nv: float,
) -> RiskState:
    if equity < clear_nv:
        return RiskState.CLEAR
    if equity < danger_nv:
        return RiskState.REDUCE_50
    if equity < warn_nv:
        return RiskState.REDUCE_80
    return RiskState.NORMAL


def _nv_ratio_from_state(state: RiskState, ratios: tuple[float, float, float, float]) -> float:
    normal, reduce_80, reduce_50, clear = ratios
    if state == RiskState.NORMAL:
        return normal
    if state == RiskState.REDUCE_80:
        return reduce_80
    if state == RiskState.REDUCE_50:
        return reduce_50
    return clear


def _dd_state_from_drawdown(
    dd: float,
    warn_dd: float,
    danger_dd: float,
    lock_dd: float,
) -> DrawdownState:
    if dd <= lock_dd:
        return DrawdownState.LOCK
    if dd <= danger_dd:
        return DrawdownState.DANGER
    if dd <= warn_dd:
        return DrawdownState.WARNING
    return DrawdownState.NORMAL


def _dd_ratio_from_state(state: DrawdownState, ratios: tuple[float, float, float, float]) -> float:
    normal, warning, danger, lock = ratios
    if state == DrawdownState.NORMAL:
        return normal
    if state == DrawdownState.WARNING:
        return warning
    if state == DrawdownState.DANGER:
        return danger
    return lock


def _build_position(entry: np.ndarray, exit_: np.ndarray, *, allow_intraday: bool = True) -> np.ndarray:
    pos = np.zeros(len(entry), dtype=int)
    prev = 0
    for i in range(len(entry)):
        if prev == 0 and entry[i]:
            if exit_[i] and (not allow_intraday):
                pos[i] = 1
            else:
                pos[i] = 0 if exit_[i] else 1
        elif prev == 1 and exit_[i]:
            pos[i] = 0
        else:
            pos[i] = prev
        prev = pos[i]
    return pos


def _compute_daily_return(
    open_s: pd.Series,
    close_s: pd.Series,
    entry: np.ndarray,
    exit_: np.ndarray,
    position: np.ndarray,
    *,
    allow_intraday: bool = True,
    sell_timing: str | None = None,
) -> np.ndarray:
    open_arr = pd.to_numeric(open_s, errors="coerce").to_numpy(dtype="float64", copy=False)
    close_arr = pd.to_numeric(close_s, errors="coerce").to_numpy(dtype="float64", copy=False)
    n = len(open_arr)
    prev_close = np.roll(close_arr, 1)
    if n > 0:
        prev_close[0] = 0.0

    oc_return = np.zeros(n, dtype="float64")
    oc_mask = open_arr != 0
    if oc_mask.any():
        oc_return[oc_mask] = close_arr[oc_mask] / open_arr[oc_mask] - 1.0

    cc_return = np.zeros(n, dtype="float64")
    cc_mask = prev_close != 0
    if cc_mask.any():
        cc_return[cc_mask] = close_arr[cc_mask] / prev_close[cc_mask] - 1.0
    if n > 0:
        cc_return[0] = 0.0

    prev_pos = np.roll(position, 1)
    if n > 0:
        prev_pos[0] = 0

    if allow_intraday:
        mask_intraday = (prev_pos == 0) & entry & exit_
        mask_open_only = (prev_pos == 0) & entry & (~exit_)
    else:
        mask_intraday = np.zeros(n, dtype=bool)
        mask_open_only = (prev_pos == 0) & entry
    mask_hold = (prev_pos == 1) & (~exit_)
    mask_close = (prev_pos == 1) & exit_

    daily = np.zeros(n, dtype="float64")
    if str(sell_timing or "").lower() == "next_open":
        daily[mask_open_only | mask_intraday] = oc_return[mask_open_only | mask_intraday]
        daily[mask_hold] = cc_return[mask_hold]
        oc_prev = np.zeros(n, dtype="float64")
        if cc_mask.any():
            oc_prev[cc_mask] = open_arr[cc_mask] / prev_close[cc_mask] - 1.0
        daily[mask_close] = oc_prev[mask_close]
    else:
        daily[mask_open_only | mask_intraday] = oc_return[mask_open_only | mask_intraday]
        daily[mask_hold | mask_close] = cc_return[mask_hold | mask_close]
    return daily


def _rebuild_daily_return(
    df: pd.DataFrame,
    *,
    entry: np.ndarray,
    exit_: np.ndarray,
    position: np.ndarray,
    allow_intraday: bool,
    sell_timing: str | None,
) -> np.ndarray:
    open_s = pd.to_numeric(df["open"], errors="raise")
    close_s = pd.to_numeric(df["close"], errors="raise")
    daily_returns = _compute_daily_return(
        open_s,
        close_s,
        entry,
        exit_,
        position,
        allow_intraday=allow_intraday,
        sell_timing=sell_timing,
    )
    if "cost_rate" not in df.columns:
        return daily_returns
    cost_rate = pd.to_numeric(df["cost_rate"], errors="coerce").fillna(0.0).to_numpy(dtype="float64")
    return (1.0 + daily_returns) * (1.0 - cost_rate) - 1.0


def apply_risk_fsm(
    daily_returns: np.ndarray,
    buy_exec: np.ndarray,
    sell_exec: np.ndarray,
    position: np.ndarray,
    *,
    enable_nv: bool = True,
    enable_dd: bool = True,
    warn_dd: float,
    danger_dd: float,
    lock_dd: float,
    nv_warn: float | None = None,
    nv_danger: float | None = None,
    nv_clear: float | None = None,
    nv_ratios: tuple[float, float, float, float] | None = None,
    dd_ratios: tuple[float, float, float, float] | None = None,
) -> dict[str, np.ndarray]:
    """基于净值/回撤阈值的风控 FSM（收盘更新，收盘换仓）。"""
    if nv_ratios is None:
        nv_ratios = _NV_RATIO_DEFAULT
    if dd_ratios is None:
        dd_ratios = _DD_RATIO_DEFAULT
    if nv_warn is None:
        nv_warn = _NV_THRESH_DEFAULT[0]
    if nv_danger is None:
        nv_danger = _NV_THRESH_DEFAULT[1]
    if nv_clear is None:
        nv_clear = _NV_THRESH_DEFAULT[2]

    nv_state = RiskState.NORMAL
    dd_state = DrawdownState.NORMAL
    nv_ratio = 1.0
    dd_ratio = 1.0

    equity = 1.0
    peak = 1.0
    cash = equity
    invested = 0.0
    current_ratio = 1.0
    pending_reduce = False
    ratio_tol = 1e-12

    n = len(daily_returns)
    risk_state = np.empty(n, dtype=object)
    nv_position_ratio = np.zeros(n, dtype="float64")
    dd_state_list = np.empty(n, dtype=object)
    dd_position_ratio = np.zeros(n, dtype="float64")
    final_position_ratio = np.zeros(n, dtype="float64")
    equity_final = np.zeros(n, dtype="float64")
    cash_equity = np.zeros(n, dtype="float64")
    invested_equity = np.zeros(n, dtype="float64")
    drawdown = np.zeros(n, dtype="float64")

    for i in range(n):
        if buy_exec[i]:
            cash = equity * (1 - current_ratio)
            invested = equity - cash

        invested = invested * (1 + daily_returns[i])
        equity = cash + invested

        if sell_exec[i]:
            cash = equity
            invested = 0.0

        if equity > peak:
            peak = equity
        dd = equity / peak - 1.0
        drawdown[i] = dd

        if enable_nv:
            nv_state = _nv_state_from_equity(equity, nv_warn, nv_danger, nv_clear)
            nv_ratio = _nv_ratio_from_state(nv_state, nv_ratios)
        else:
            nv_state = RiskState.NORMAL
            nv_ratio = 1.0
        if enable_dd:
            dd_state = _dd_state_from_drawdown(dd, warn_dd, danger_dd, lock_dd)
            dd_ratio = _dd_ratio_from_state(dd_state, dd_ratios)
        else:
            dd_state = DrawdownState.NORMAL
            dd_ratio = 1.0

        next_ratio = nv_ratio if nv_ratio < dd_ratio else dd_ratio

        if pending_reduce:
            if next_ratio < current_ratio:
                current_ratio = next_ratio
                if position[i] == 1:
                    cash = equity * (1 - current_ratio)
                    invested = equity - cash
                else:
                    cash = equity
                    invested = 0.0
            pending_reduce = False

        if abs(next_ratio - current_ratio) > ratio_tol:
            # 买入执行日触发减仓，延迟到下一交易日收盘复核（信号日视角为 T+2）
            if next_ratio < current_ratio and buy_exec[i] and position[i] == 1:
                pending_reduce = True
            else:
                current_ratio = next_ratio
                if position[i] == 1:
                    cash = equity * (1 - current_ratio)
                    invested = equity - cash
                else:
                    cash = equity
                    invested = 0.0

        risk_state[i] = nv_state.name
        nv_position_ratio[i] = nv_ratio
        dd_state_list[i] = dd_state.name
        dd_position_ratio[i] = dd_ratio
        final_position_ratio[i] = current_ratio
        equity_final[i] = equity
        cash_equity[i] = cash
        invested_equity[i] = invested

    return {
        "risk_state": risk_state,
        "nv_position_ratio": nv_position_ratio,
        "drawdown": drawdown,
        "dd_state": dd_state_list,
        "dd_position_ratio": dd_position_ratio,
        "final_position_ratio": final_position_ratio,
        "equity_final": equity_final,
        "cash_equity": cash_equity,
        "invested_equity": invested_equity,
    }


def _resolve_effective_position_ratio(
    *,
    raw_ratio: pd.Series | np.ndarray | None,
    final_ratio: pd.Series | np.ndarray,
) -> np.ndarray:
    final_ser = pd.Series(final_ratio, dtype="float64")
    final_arr = pd.to_numeric(final_ser, errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy(dtype="float64")
    if raw_ratio is None:
        return final_arr
    raw_ser = pd.Series(raw_ratio, dtype="float64")
    raw_arr = pd.to_numeric(raw_ser, errors="coerce").fillna(0.0).clip(lower=0.0).to_numpy(dtype="float64")
    return np.minimum(raw_arr, final_arr)


def apply_risk_control(
    df: pd.DataFrame,
    *,
    enable_nv: bool = True,
    enable_dd: bool = True,
    warn_dd: float = -0.10,
    danger_dd: float = -0.20,
    lock_dd: float = -0.30,
    nv_warn: float = 0.9,
    nv_danger: float = 0.8,
    nv_clear: float = 0.5,
    nv_ratios: tuple[float, float, float, float] | None = None,
    dd_ratios: tuple[float, float, float, float] | None = None,
    keep_raw_net_value: bool = True,
    allow_intraday: bool | None = None,
    execution_policy=None,
) -> pd.DataFrame:
    """
    对净值序列应用风控，输出 risk_* 相关字段，并用风控后净值覆盖 net_value。
    """
    out = df.copy()

    if COL_TRADE_DATE in out.columns:
        if not pd.api.types.is_datetime64_any_dtype(out[COL_TRADE_DATE]):
            out[COL_TRADE_DATE] = pd.to_datetime(out[COL_TRADE_DATE], errors="raise").dt.normalize()
        if out[COL_TRADE_DATE].isna().any():
            bad = out.loc[out[COL_TRADE_DATE].isna()].head(5).to_dict(orient="records")
            raise DataValidationError(f"trade_date 存在 NaT（示例：{bad}）")
        if not out[COL_TRADE_DATE].is_monotonic_increasing:
            out = out.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)

    for col in ("open", "close", SIGNAL_COL_DIRECTION):
        if col not in out.columns:
            raise DataValidationError(f"risk_control 缺少列: {col}")

    direction = normalize_direction_series(out[SIGNAL_COL_DIRECTION])
    entry = direction.shift(1).eq(DIRECTION_BUY).to_numpy(dtype=bool)
    sell_timing = getattr(execution_policy, "sell_timing", None) if execution_policy else None
    if sell_timing == "next_open":
        exit_ = direction.shift(1).eq(DIRECTION_SELL).to_numpy(dtype=bool)
    else:
        exit_ = direction.eq(DIRECTION_SELL).to_numpy(dtype=bool)
    if allow_intraday is None:
        allow_intraday = False

    if "position" in out.columns:
        position = pd.to_numeric(out["position"], errors="raise").fillna(0).astype(int).to_numpy()
    else:
        position = _build_position(entry, exit_, allow_intraday=allow_intraday)
        out["position"] = position

    prev_pos = np.roll(position, 1)
    prev_pos[0] = 0
    buy_exec = (prev_pos == 0) & entry
    if allow_intraday:
        sell_exec = ((prev_pos == 1) & exit_) | ((prev_pos == 0) & entry & exit_)
    else:
        sell_exec = (prev_pos == 1) & exit_

    rebuilt_daily_returns = None
    if "daily_return" in out.columns:
        daily_returns = pd.to_numeric(out["daily_return"], errors="coerce").to_numpy(dtype="float64")
        missing_mask = np.isnan(daily_returns)
        if missing_mask.any():
            rebuilt_daily_returns = _rebuild_daily_return(
                out,
                entry=entry,
                exit_=exit_,
                position=position,
                allow_intraday=allow_intraday,
                sell_timing=sell_timing,
            )
            daily_returns = daily_returns.copy()
            daily_returns[missing_mask] = rebuilt_daily_returns[missing_mask]
    else:
        daily_returns = _rebuild_daily_return(
            out,
            entry=entry,
            exit_=exit_,
            position=position,
            allow_intraday=allow_intraday,
            sell_timing=sell_timing,
        )
    if np.isnan(daily_returns).any():
        bad_cols = [COL_TRADE_DATE, "open", "close", SIGNAL_COL_DIRECTION, "position", "daily_return", "cost_rate"]
        sample = out.loc[np.isnan(daily_returns), [c for c in bad_cols if c in out.columns]].head(5).to_dict(orient="records")
        raise DataValidationError(f"daily_return 存在 NaN，且无法根据价格重建（示例：{sample}）。")
    out["daily_return"] = daily_returns

    risk_cols = apply_risk_fsm(
        daily_returns,
        buy_exec,
        sell_exec,
        position,
        enable_nv=enable_nv,
        enable_dd=enable_dd,
        warn_dd=warn_dd,
        danger_dd=danger_dd,
        lock_dd=lock_dd,
        nv_warn=nv_warn,
        nv_danger=nv_danger,
        nv_clear=nv_clear,
        nv_ratios=nv_ratios,
        dd_ratios=dd_ratios,
    )
    for key, val in risk_cols.items():
        out[key] = val

    raw_ratio = None
    if "utilization_rate" in out.columns:
        raw_ratio = pd.to_numeric(out["utilization_rate"], errors="coerce").fillna(0.0)
        if "utilization_rate_raw" not in out.columns:
            out["utilization_rate_raw"] = raw_ratio
    elif "position" in out.columns:
        raw_ratio = pd.to_numeric(out["position"], errors="coerce").fillna(0.0)

    out["effective_position_ratio"] = _resolve_effective_position_ratio(
        raw_ratio=raw_ratio,
        final_ratio=out["final_position_ratio"],
    )
    if keep_raw_net_value and "net_value" in out.columns and "net_value_raw" not in out.columns:
        out["net_value_raw"] = out["net_value"]
    out["net_value"] = out["equity_final"]
    out["utilization_rate"] = out["effective_position_ratio"]
    return out
