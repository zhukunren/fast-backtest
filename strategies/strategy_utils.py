from __future__ import annotations

import os
import numpy as np
import pandas as pd

try:
    from numba import njit
except Exception:
    njit = None

_INDEX_CACHE: dict = {}
_T1_SHIFT_TOTAL = 0
_T1_SHIFT_FAIL_TOTAL = 0


def _t1_log_aggregate_enabled() -> bool:
    val = os.environ.get("T1_LOG_AGG", "")
    return str(val).strip().lower() in {"1", "true", "yes", "y", "on"}


def _add_t1_stats(shift_cnt: int, shift_fail_cnt: int) -> None:
    global _T1_SHIFT_TOTAL, _T1_SHIFT_FAIL_TOTAL
    if shift_cnt:
        _T1_SHIFT_TOTAL += int(shift_cnt)
    if shift_fail_cnt:
        _T1_SHIFT_FAIL_TOTAL += int(shift_fail_cnt)


def reset_t1_stats() -> None:
    global _T1_SHIFT_TOTAL, _T1_SHIFT_FAIL_TOTAL
    _T1_SHIFT_TOTAL = 0
    _T1_SHIFT_FAIL_TOTAL = 0


def get_t1_stats(*, clear: bool = True) -> dict:
    global _T1_SHIFT_TOTAL, _T1_SHIFT_FAIL_TOTAL
    out = {"shift": int(_T1_SHIFT_TOTAL), "shift_fail": int(_T1_SHIFT_FAIL_TOTAL)}
    if clear:
        _T1_SHIFT_TOTAL = 0
        _T1_SHIFT_FAIL_TOTAL = 0
    return out


def _count_t1_shifts(buy_raw: np.ndarray, sell_raw: np.ndarray) -> tuple[int, int]:
    n = len(buy_raw)
    in_trade = False
    buy_pos = -1
    pending_sell_pos = -1
    shift_cnt = 0
    shift_fail_cnt = 0

    for i in range(n):
        if not in_trade:
            if buy_raw[i] and i < n - 1:
                in_trade = True
                buy_pos = i
                pending_sell_pos = -1
            continue

        if buy_pos < 0:
            in_trade = False
            pending_sell_pos = -1
            continue

        if pending_sell_pos >= 0:
            if i >= pending_sell_pos:
                in_trade = False
                buy_pos = -1
                pending_sell_pos = -1
            continue

        if sell_raw[i] and (i > buy_pos):
            if i == buy_pos + 1:
                pending_sell_pos = i + 1
                if pending_sell_pos < n:
                    shift_cnt += 1
                    continue
                shift_fail_cnt += 1
                in_trade = False
                buy_pos = -1
                pending_sell_pos = -1
                continue

            in_trade = False
            buy_pos = -1
            continue

    return shift_cnt, shift_fail_cnt


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = df.columns.astype(str).str.lower()
    if "ts_code" in df.columns and "stock_code" not in df.columns:
        df = df.rename(columns={"ts_code": "stock_code"})
    if "vol" in df.columns and "volume" not in df.columns:
        df = df.rename(columns={"vol": "volume"})
    return df


def parse_trade_date(df: pd.DataFrame) -> pd.DataFrame:
    date_col = None
    for c in ("trade_date", "date", "datetime"):
        if c in df.columns:
            date_col = c
            break

    if date_col is not None:
        df[date_col] = pd.to_datetime(df[date_col], errors="raise").dt.normalize()
        if df[date_col].isna().any():
            bad = df.loc[df[date_col].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"{date_col} has invalid dates: {bad}")
        df["trade_date"] = df[date_col]
    else:
        df = df.reset_index(drop=False)
        idx_col = df.columns[0]
        df["trade_date"] = pd.to_datetime(df[idx_col], errors="raise").dt.normalize()
        if df["trade_date"].isna().any():
            bad = df.loc[df["trade_date"].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"index dates invalid: {bad}")
        df = df.drop(columns=[idx_col])

    return df


def validate_required_columns(df: pd.DataFrame) -> None:
    required = ["open", "high", "low", "close", "volume", "stock_code"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")

    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="raise")
        if df[c].isna().any():
            bad = df.loc[df[c].isna(), ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
            raise ValueError(f"{c} contains NaN: {bad}")

    if df["stock_code"].isna().any() or (df["stock_code"].astype(str).str.strip() == "").any():
        bad = df.loc[
            df["stock_code"].isna() | (df["stock_code"].astype(str).str.strip() == ""),
            ["trade_date", "stock_code"],
        ].head(5)
        raise ValueError(f"stock_code contains empty values: {bad.to_dict(orient='records')}")


def validate_no_duplicate_dates(df: pd.DataFrame) -> None:
    dup_mask = df["trade_date"].duplicated(keep=False)
    if dup_mask.any():
        sample = df.loc[dup_mask, "trade_date"].head(10).astype(str).tolist()
        raise ValueError(f"trade_date has duplicates: {sample}")


def validate_sort_spec_columns(df: pd.DataFrame, sort_spec: object) -> None:
    if sort_spec is None:
        raise ValueError("sort_spec is required")

    if isinstance(sort_spec, str):
        tokens = [x.strip() for x in sort_spec.split(",")]
    elif isinstance(sort_spec, (list, tuple)):
        tokens = list(sort_spec)
    else:
        raise ValueError(f"sort_spec type not supported: {type(sort_spec).__name__}")

    cols: list[str] = []
    for tok in tokens:
        if tok is None:
            continue
        if isinstance(tok, (list, tuple)) and len(tok) == 2:
            col = str(tok[0]).strip()
        else:
            s = str(tok).strip()
            if s.startswith("-") or s.startswith("+"):
                s = s[1:].strip()
            col = s
        if not col or col.lower() == "trade_date":
            continue
        cols.append(col)

    if not cols:
        raise ValueError("sort_spec resolves to empty columns")

    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"sort_spec columns missing: {missing}")


def align_timing_signal(timing_ok: pd.Series, df: pd.DataFrame) -> pd.Series:
    if not isinstance(timing_ok, pd.Series):
        timing_ok = pd.Series(timing_ok, index=df.index)

    if not timing_ok.index.equals(df.index):
        if isinstance(timing_ok.index, pd.DatetimeIndex) and "trade_date" in df.columns:
            timing_ok = timing_ok[~timing_ok.index.duplicated(keep="last")]
            timing_ok = pd.Series(df["trade_date"].map(timing_ok), index=df.index)
        elif len(timing_ok) == len(df):
            timing_ok = timing_ok.reset_index(drop=True)
            timing_ok.index = df.index
        else:
            raise ValueError(
                "timing_ok must align with df: "
                f"len(timing_ok)={len(timing_ok)} len(df)={len(df)}"
            )

    return timing_ok.fillna(False).astype(bool)


def read_index_cached(
    symbol_code: str,
    df: pd.DataFrame,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    columns: list[str] | None = None,
) -> pd.DataFrame:
    from data import read_day_from_mysql

    if start_date is None or end_date is None:
        if df.empty:
            raise ValueError("df is empty; cannot infer index date range.")
        start_ts = pd.Timestamp(df["trade_date"].iloc[0]).normalize()
        end_ts = pd.Timestamp(df["trade_date"].iloc[-1]).normalize()
        if start_date is None:
            start_date = start_ts.strftime("%Y%m%d")
        if end_date is None:
            end_date = end_ts.strftime("%Y%m%d")

    cols_key = tuple(columns) if columns else None
    key = (str(symbol_code), str(start_date or ""), str(end_date or ""), cols_key)

    if key in _INDEX_CACHE:
        return _INDEX_CACHE[key].copy()

    out = read_day_from_mysql(
        str(symbol_code),
        symbol_type="index",
        start_date=start_date,
        end_date=end_date,
        columns=columns,
    )
    _INDEX_CACHE[key] = out
    return out.copy()


def _apply_trade_state_machine_py(
    buy_raw: np.ndarray,
    sell_raw: np.ndarray,
    trade_dates: np.ndarray | None = None,
    stock_code: str | None = None,
    print_on_shift: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """状态机（A股 T+1）：买入次日开盘成交，卖出当日收盘成交；若买入后次日触发卖出则顺延一天。"""
    n = len(buy_raw)
    buy_trade = np.zeros(n, dtype=bool)
    sell_trade = np.zeros(n, dtype=bool)

    in_trade = False
    buy_pos: int | None = None
    pending_sell_pos: int | None = None

    if trade_dates is None:
        trade_dates = np.array([""] * n)
    code_val = str(stock_code or "")
    shift_cnt = 0
    shift_fail_cnt = 0

    for i in range(n):
        if not in_trade:
            if buy_raw[i] and i < n - 1:
                buy_trade[i] = True
                in_trade = True
                buy_pos = i
                pending_sell_pos = None
            continue

        if buy_pos is None:
            in_trade = False
            pending_sell_pos = None
            continue

        if pending_sell_pos is not None:
            if i >= pending_sell_pos:
                sell_trade[i] = True
                in_trade = False
                buy_pos = None
                pending_sell_pos = None
            continue

        if sell_raw[i] and (i > buy_pos):
            if i == buy_pos + 1:
                pending_sell_pos = i + 1
                if pending_sell_pos < n:
                    shift_cnt += 1
                    continue

                shift_fail_cnt += 1
                sell_trade[i] = True
                in_trade = False
                buy_pos = None
                pending_sell_pos = None
                continue

            sell_trade[i] = True
            in_trade = False
            buy_pos = None
            continue

    _add_t1_stats(shift_cnt, shift_fail_cnt)

    if print_on_shift and (not _t1_log_aggregate_enabled()) and (shift_cnt or shift_fail_cnt):
        code_label = code_val if code_val else "UNKNOWN"
        parts = []
        if shift_cnt:
            parts.append(f"顺延{shift_cnt}次")
        if shift_fail_cnt:
            parts.append(f"无法顺延{shift_fail_cnt}次")
        summary = "，".join(parts)
        print(f"[T+1] {code_label} 买入后次日卖出信号汇总：{summary}")

    return buy_trade, sell_trade


def _should_use_state_machine_jit() -> bool:
    """Return True if JIT is enabled and available."""
    use_jit = True
    try:
        from config import get_config

        cfg = get_config()
        if hasattr(cfg, "state_machine_jit"):
            use_jit = bool(getattr(cfg, "state_machine_jit"))
        else:
            use_jit = bool(getattr(cfg.performance, "state_machine_jit", True))
    except Exception:
        use_jit = True
    return bool(use_jit) and (njit is not None)


if njit is not None:

    @njit(cache=True)
    def _apply_trade_state_machine_jit(
        buy_raw: np.ndarray,
        sell_raw: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Numba JIT version of the state machine (no printing, no trade_dates)."""
        n = len(buy_raw)
        buy_trade = np.zeros(n, dtype=np.bool_)
        sell_trade = np.zeros(n, dtype=np.bool_)

        in_trade = False
        buy_pos = -1
        pending_sell_pos = -1

        for i in range(n):
            if not in_trade:
                if buy_raw[i] and i < n - 1:
                    buy_trade[i] = True
                    in_trade = True
                    buy_pos = i
                    pending_sell_pos = -1
                continue

            if buy_pos < 0:
                in_trade = False
                pending_sell_pos = -1
                continue

            if pending_sell_pos >= 0:
                if i >= pending_sell_pos:
                    sell_trade[i] = True
                    in_trade = False
                    buy_pos = -1
                    pending_sell_pos = -1
                continue

            if sell_raw[i] and (i > buy_pos):
                if i == buy_pos + 1:
                    pending_sell_pos = i + 1
                    if pending_sell_pos < n:
                        continue
                    sell_trade[i] = True
                    in_trade = False
                    buy_pos = -1
                    pending_sell_pos = -1
                    continue

                sell_trade[i] = True
                in_trade = False
                buy_pos = -1
                continue

        return buy_trade, sell_trade
else:
    _apply_trade_state_machine_jit = None


def apply_trade_state_machine(
    buy_raw: np.ndarray,
    sell_raw: np.ndarray,
    trade_dates: np.ndarray | None = None,
    stock_code: str | None = None,
    print_on_shift: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """State machine with optional JIT path controlled by config."""
    if _should_use_state_machine_jit() and _apply_trade_state_machine_jit is not None:
        try:
            out = _apply_trade_state_machine_jit(buy_raw, sell_raw)
            if _t1_log_aggregate_enabled():
                shift_cnt, shift_fail_cnt = _count_t1_shifts(buy_raw, sell_raw)
                _add_t1_stats(shift_cnt, shift_fail_cnt)
            return out
        except Exception:
            pass
    return _apply_trade_state_machine_py(
        buy_raw,
        sell_raw,
        trade_dates=trade_dates,
        stock_code=stock_code,
        print_on_shift=print_on_shift,
    )
