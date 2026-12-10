"""Native feature and signal helpers for the bulk RSI strategy family."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial

import numpy as np

from strategies.api import SharedFeatureGraph as FeatureGraph
from strategies.native_feature_runtime import (
    finite_clip,
    make_native_stock_feature_graph,
    safe_divide,
    stock_ema,
    stock_pct_change,
    stock_rolling,
    stock_rsi,
)

_BULK_OUTPUTS = ("em", "es", "rf", "rs", "r1", "r5", "ls", "vm", "vr", "score")


def _bulk_rsi_features(
    values: Mapping[str, np.ndarray],
    stock_ids: np.ndarray,
    *,
    fast_span: int,
    slow_span: int,
    rsi_long: int,
    volume_window: int,
) -> Mapping[str, object]:
    close = values["close"]
    open_ = values["open"]
    low = values["low"]
    volume = values["volume"]
    em = stock_ema(close, stock_ids, fast_span)
    es = stock_ema(close, stock_ids, slow_span)
    rf = stock_rsi(close, stock_ids, 4)
    rs = stock_rsi(close, stock_ids, rsi_long)
    r1 = stock_pct_change(close, stock_ids, 1)
    r5 = stock_pct_change(close, stock_ids, 5)
    # Mutate only newly allocated workspaces, never inputs or exported columns.
    ls = np.minimum(open_, close)
    np.subtract(ls, low, out=ls)
    with np.errstate(divide="ignore", invalid="ignore"):
        np.divide(ls, close, out=ls, where=close != 0)
    ls[close == 0] = np.nan
    np.clip(ls, 0.0, 0.2, out=ls)
    vm = stock_rolling(volume, stock_ids, volume_window)
    vr = safe_divide(volume, vm)
    score = 50.0 - rf
    np.divide(score, 50.0, out=score)
    np.clip(score, -0.5, 1.0, out=score)
    term = finite_clip(ls, 0.0, 0.12)
    np.multiply(0.5, term, out=term)
    np.add(score, term, out=score)
    del term
    term = safe_divide(em, es)
    np.subtract(term, 1.0, out=term)
    np.clip(term, -0.08, 0.18, out=term)
    np.multiply(0.6, term, out=term)
    np.add(score, term, out=score)
    del term
    term = np.negative(r1)
    np.clip(term, -0.08, 0.12, out=term)
    np.multiply(0.3, term, out=term)
    np.add(score, term, out=score)
    del term
    score[~np.isfinite(score)] = -1.0e9
    return {"em": em, "es": es, "rf": rf, "rs": rs, "r1": r1, "r5": r5, "ls": ls, "vm": vm, "vr": vr, "score": score}


def make_bulk_rsi_feature_graph(
    *, kernel_id: str, fast_span: int, slow_span: int, rsi_long: int, volume_window: int
) -> FeatureGraph:
    builder = partial(
        _bulk_rsi_features,
        fast_span=int(fast_span),
        slow_span=int(slow_span),
        rsi_long=int(rsi_long),
        volume_window=int(volume_window),
    )
    return make_native_stock_feature_graph(
        kernel_id=kernel_id,
        input_names=("open", "low", "close", "volume"),
        output_names=_BULK_OUTPUTS,
        builder=builder,
        lookback=max(int(slow_span), int(rsi_long), int(volume_window)),
        warmup=max(int(slow_span), int(rsi_long), int(volume_window)),
    )


def build_bulk_rsi_signals(
    frame,
    *,
    fast_span: int,
    rsi_entry: float,
    rsi_exit: float,
    rsi_long_name: str = "rs",
    holding_period: int,
    sort_spec: object = ("-score",),
) -> tuple[np.ndarray, np.ndarray, object]:
    """Build bulk RSI raw signals from already materialized native features."""
    import pandas as pd

    required = {"em", "es", "rf", rsi_long_name, "r5", "ls", "vr", "r1", "close"}
    missing = sorted(required - set(frame.columns), key=str.casefold)
    if missing:
        raise ValueError(f"native bulk RSI signal stage is missing columns: {missing}")
    codes = frame["stock_code"]
    buy_cond = (
        (frame["em"] >= frame["es"] * 0.98)
        & (frame["rf"] > float(rsi_entry))
        & (frame["rf"].groupby(codes, sort=False).shift(1) <= float(rsi_entry))
        & (frame["rf"] > frame[rsi_long_name])
        & (frame["r5"] > -0.12)
        & ((frame["ls"] > 0.008) | (frame["close"] > frame["open"]))
        & (frame["vr"] > 0.85)
    ).fillna(False)
    sell_cond = (
        buy_cond.groupby(codes, sort=False).shift(int(holding_period), fill_value=False)
        | (frame["rf"] > float(rsi_exit))
        | (frame["close"] < frame["em"])
        | (frame["r1"] < -0.05)
    ).fillna(False)
    result = frame.copy(deep=False)
    from strategies.api import apply_guardrails

    buy_raw, sell_raw, result = apply_guardrails(
        result,
        pd.Series(buy_cond.to_numpy(dtype=bool), index=frame.index),
        pd.Series(sell_cond.to_numpy(dtype=bool), index=frame.index),
        sort_spec,
    )
    return buy_raw, sell_raw, result


__all__ = ["build_bulk_rsi_signals", "make_bulk_rsi_feature_graph"]
