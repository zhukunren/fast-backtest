"""Optional, chunked observations of completed account results.

This projection has no strategy hooks and performs no IO. Missing account data
stays missing; zero returns are emitted only from an observed flat equity path.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

OBSERVATION_SCHEMA = "account-observations-v1"


def iter_daily_net_returns(payload, *, chunk_size=256):
    if chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    frame = payload.equity_curve
    if frame is None or frame.empty or not {"trade_date", "sum_net_value"}.issubset(frame.columns):
        return
    work = frame.loc[:, ["trade_date", "sum_net_value"]].copy()
    work["trade_date"] = pd.to_datetime(work["trade_date"], errors="raise")
    if work["trade_date"].isna().any() or work["trade_date"].duplicated().any():
        raise ValueError("account observations require unique nonmissing dates")
    work = work.sort_values("trade_date", kind="stable")
    values = pd.to_numeric(work["sum_net_value"], errors="raise").to_numpy(dtype=float)
    # The framework curve uses initial net capital 1.0, including first-day costs.
    previous = np.concatenate(([1.0], values[:-1]))
    valid = np.isfinite(values) & np.isfinite(previous) & (previous > 0)
    returns = np.full(len(values), np.nan)
    np.divide(values, previous, out=returns, where=valid)
    returns -= 1.0
    dates = work["trade_date"].dt.strftime("%Y-%m-%d").tolist()
    if len(set(dates)) != len(dates):
        raise ValueError("account observations require daily dates")
    for start in range(0, len(values), chunk_size):
        yield [
            (dates[index], float(returns[index]) if np.isfinite(returns[index]) else None)
            for index in range(start, min(start + chunk_size, len(values)))
        ]


def fill_events_available(payload):
    execution = payload.execution
    fills = getattr(execution, "fills_df", None)
    risk = getattr(execution, "risk_fills_df", None)
    return fills is not None and all(
        frame is None or frame.empty or {"trade_date", "stock_code", "side"}.issubset(frame.columns)
        for frame in (fills, risk)
    )


def iter_fill_events(payload, *, chunk_size=256):
    """Actual fill events; date, stock and direction, including risk fills.

    Repeated fills remain in storage. Set overlap deliberately ignores quantities
    and repeated fills, and is never a claim of account/execution equivalence.
    """
    if not fill_events_available(payload):
        return
    chunk = []
    for frame in (payload.execution.fills_df, getattr(payload.execution, "risk_fills_df", None)):
        if frame is None or frame.empty:
            continue
        for date, stock, side in frame.loc[:, ["trade_date", "stock_code", "side"]].itertuples(index=False, name=None):
            date = pd.Timestamp(date)
            side = str(side).strip().lower()
            if pd.isna(date) or pd.isna(stock) or not str(stock).strip() or side not in {"buy", "sell"}:
                raise ValueError("fill observations require date, stock and buy/sell direction")
            chunk.append((date.strftime("%Y-%m-%d"), str(stock), side))
            if len(chunk) == chunk_size:
                yield chunk
                chunk = []
    if chunk:
        yield chunk
