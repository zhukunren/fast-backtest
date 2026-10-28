from __future__ import annotations

from collections.abc import Mapping as _local_bulk_profiles_Mapping
from functools import partial as _local_bulk_profiles_partial

import numpy as _local_bulk_profiles_np
import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_required_columns
from data.timing_readers import read_index_for_timing
from strategies.api import (
    BaseStrategy,
    apply_guardrails,
    compute_feature_batch,
    compute_signal_batch,
    resolve_backtest_window,
)
from strategies.api import SharedFeatureGraph as _local_bulk_profiles_FeatureGraph
from strategies.api import finite_clip as _local_bulk_profiles_finite_clip
from strategies.api import make_native_stock_feature_graph as _local_bulk_profiles_make_native_stock_feature_graph
from strategies.api import safe_divide as _local_bulk_profiles_safe_divide
from strategies.api import stock_ema as _local_bulk_profiles_stock_ema
from strategies.api import stock_pct_change as _local_bulk_profiles_stock_pct_change
from strategies.api import stock_rolling as _local_bulk_profiles_stock_rolling
from strategies.api import stock_shift as _local_bulk_profiles_stock_shift

# Strategy-owned formulas; no cross-strategy imports or feature state.


def _local_bulk_profiles_build_bulk_rsi_signals(
    frame,
    *,
    fast_span: int,
    rsi_entry: float,
    rsi_exit: float,
    rsi_long_name: str = "rs",
    holding_period: int,
    sort_spec: object = ("-score",),
) -> tuple[_local_bulk_profiles_np.ndarray, _local_bulk_profiles_np.ndarray, object]:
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
    return (buy_raw, sell_raw, result)


def _local_bulk_profiles_stock_rsi(values: object, stock_ids: np.ndarray, window: int) -> np.ndarray:
    current = np.asarray(values, dtype=np.float64)
    delta = current - _local_bulk_profiles_stock_shift(current, stock_ids, 1)
    gain = np.where(np.isfinite(delta), np.maximum(delta, 0.0), np.nan)
    loss = np.where(np.isfinite(delta), np.maximum(-delta, 0.0), np.nan)
    average_gain = _local_bulk_profiles_stock_rolling(gain, stock_ids, window)
    average_loss = _local_bulk_profiles_stock_rolling(loss, stock_ids, window)
    with np.errstate(divide="ignore", invalid="ignore"):
        relative = np.divide(
            average_gain, average_loss, out=np.full(len(current), np.nan, dtype=np.float64), where=average_loss != 0
        )
        output = 100.0 - (100.0 / (1.0 + relative))
    return output


def _local_bulk_profiles_bulk_rsi_features(
    values: _local_bulk_profiles_Mapping[str, _local_bulk_profiles_np.ndarray],
    stock_ids: _local_bulk_profiles_np.ndarray,
    *,
    fast_span: int,
    slow_span: int,
    rsi_long: int,
    volume_window: int,
) -> _local_bulk_profiles_Mapping[str, object]:
    close = values["close"]
    open_ = values["open"]
    low = values["low"]
    volume = values["volume"]
    em = _local_bulk_profiles_stock_ema(close, stock_ids, fast_span)
    es = _local_bulk_profiles_stock_ema(close, stock_ids, slow_span)
    rf = _local_bulk_profiles_stock_rsi(close, stock_ids, 4)
    rs = _local_bulk_profiles_stock_rsi(close, stock_ids, rsi_long)
    r1 = _local_bulk_profiles_stock_pct_change(close, stock_ids, 1)
    r5 = _local_bulk_profiles_stock_pct_change(close, stock_ids, 5)
    lower_body = _local_bulk_profiles_np.minimum(open_, close)
    ls = _local_bulk_profiles_finite_clip(_local_bulk_profiles_safe_divide(lower_body - low, close), 0.0, 0.2)
    vm = _local_bulk_profiles_stock_rolling(volume, stock_ids, volume_window)
    vr = _local_bulk_profiles_safe_divide(volume, vm)
    raw = (
        _local_bulk_profiles_finite_clip(_local_bulk_profiles_safe_divide(50.0 - rf, 50.0), -0.5, 1.0)
        + 0.5 * _local_bulk_profiles_finite_clip(ls, 0.0, 0.12)
        + 0.6 * _local_bulk_profiles_finite_clip(_local_bulk_profiles_safe_divide(em, es) - 1.0, -0.08, 0.18)
        + 0.3 * _local_bulk_profiles_finite_clip(-r1, -0.08, 0.12)
    )
    score = _local_bulk_profiles_np.where(_local_bulk_profiles_np.isfinite(raw), raw, -1000000000.0).astype(
        _local_bulk_profiles_np.float64, copy=False
    )
    return {"em": em, "es": es, "rf": rf, "rs": rs, "r1": r1, "r5": r5, "ls": ls, "vm": vm, "vr": vr, "score": score}


_local_bulk_profiles_BULK_OUTPUTS = ("em", "es", "rf", "rs", "r1", "r5", "ls", "vm", "vr", "score")


def _local_bulk_profiles_make_bulk_rsi_feature_graph(
    *, kernel_id: str, fast_span: int, slow_span: int, rsi_long: int, volume_window: int
) -> _local_bulk_profiles_FeatureGraph:
    builder = _local_bulk_profiles_partial(
        _local_bulk_profiles_bulk_rsi_features,
        fast_span=int(fast_span),
        slow_span=int(slow_span),
        rsi_long=int(rsi_long),
        volume_window=int(volume_window),
    )
    return _local_bulk_profiles_make_native_stock_feature_graph(
        kernel_id=kernel_id,
        input_names=("open", "low", "close", "volume"),
        output_names=_local_bulk_profiles_BULK_OUTPUTS,
        builder=builder,
        lookback=max(int(slow_span), int(rsi_long), int(volume_window)),
        warmup=max(int(slow_span), int(rsi_long), int(volume_window)),
    )


build_bulk_rsi_signals = _local_bulk_profiles_build_bulk_rsi_signals
make_bulk_rsi_feature_graph = _local_bulk_profiles_make_bulk_rsi_feature_graph

"""Auto-generated bulk strategy 215: rsi reclaim."""


def _s(v):
    return v.astype("float64", copy=False) if isinstance(v, pd.Series) else pd.Series(v, dtype="float64")


def _grouped_rolling(x, codes, n, method="mean"):
    grouped = _s(x).groupby(codes, sort=False).rolling(n, min_periods=n)
    return getattr(grouped, method)().reset_index(level=0, drop=True)


def ema(x, n, codes=None):
    x = _s(x)
    if codes is None:
        return x.ewm(span=n, adjust=False, min_periods=n).mean()
    return x.groupby(codes, sort=False).ewm(span=n, adjust=False, min_periods=n).mean().reset_index(level=0, drop=True)


def rsi(x, n, codes=None):
    x = _s(x)
    d = x.groupby(codes, sort=False).diff() if codes is not None else x.diff()
    g = d.clip(lower=0.0)
    loss = -d.clip(upper=0.0)
    ag = _grouped_rolling(g, codes, n) if codes is not None else g.rolling(n, min_periods=n).mean()
    al = _grouped_rolling(loss, codes, n) if codes is not None else loss.rolling(n, min_periods=n).mean()
    rs = ag / al.mask(al == 0.0)
    return 100.0 - (100.0 / (1.0 + rs))


def macd(x, f, s, g, codes=None):
    x = _s(x)
    ef = ema(x, f, codes)
    es = ema(x, s, codes)
    m = ef - es
    sig = ema(m, g, codes)
    return m, sig


def atr(h, low, c, n, codes=None):
    h = _s(h)
    low = _s(low)
    c = _s(c)
    p = c.groupby(codes, sort=False).shift(1) if codes is not None else c.shift(1)
    tr = pd.concat([h - low, (h - p).abs(), (low - p).abs()], axis=1).max(axis=1)
    return _grouped_rolling(tr, codes, n) if codes is not None else tr.rolling(n, min_periods=n).mean()


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 3,
    "portfolio_num_i": 1,
    "generated_batch": "bulk_1000",
    "generated_family": "rsi_reclaim",
    "generated_ordinal": 215,
}

FEATURE_GRAPH = make_bulk_rsi_feature_graph(
    kernel_id="bulk_0215_rsi_reclaim_native_features", fast_span=32, slow_span=52, rsi_long=24, volume_window=14
)


def build_time_ok(stock_code):
    cfg, sd, ed = resolve_backtest_window(stock_code)
    idx = read_index_for_timing(
        "000905.SH",
        pd.DataFrame(),
        start_date=sd,
        end_date=ed,
        columns=["trade_date", "close", "open", "high", "low", "volume"],
        cfg=cfg,
    )
    if idx is None or idx.empty:
        raise ValueError("index data empty")
    idx = idx.copy()
    idx["trade_date"] = pd.to_datetime(idx["trade_date"], errors="raise").dt.normalize()
    idx = idx.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    idx["close"] = pd.to_numeric(idx["close"], errors="raise")
    idx["ef"] = idx["close"].ewm(span=5, adjust=False, min_periods=5).mean()
    idx["es"] = idx["close"].ewm(span=52, adjust=False, min_periods=52).mean()
    idx["time_ok"] = (idx["ef"] > idx["es"]) & (idx["close"] > idx["es"])
    idx["time_ok"] = idx["time_ok"].fillna(False).astype(bool)
    return idx[["trade_date", "time_ok"]]


def _build_panel_frame(df):
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df["stock_code"] = df["stock_code"].astype(str).str.strip().str.upper()
    df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    if bool(df.duplicated(["stock_code", "trade_date"], keep=False).any()):
        raise ValueError("duplicate stock_code/trade_date rows")
    validate_required_columns(df)
    codes = df["stock_code"]
    df["em"] = ema(df["close"], 32, codes)
    df["es"] = ema(df["close"], 52, codes)
    df["rf"] = rsi(df["close"], 4, codes)
    df["rs"] = rsi(df["close"], 24, codes)
    df["r1"] = df["close"].groupby(codes, sort=False).pct_change(1)
    df["r5"] = df["close"].groupby(codes, sort=False).pct_change(5)
    lb = np.minimum(df["open"], df["close"])
    df["ls"] = ((lb - df["low"]) / df["close"]).clip(0.0, 0.2)
    df["vm"] = _grouped_rolling(df["volume"], codes, 14)
    df["vr"] = (df["volume"] / df["vm"]).replace([np.inf, -np.inf], np.nan)
    raw = (
        ((50.0 - df["rf"]) / 50.0).clip(-0.5, 1.0)
        + 0.5 * df["ls"].clip(0.0, 0.12)
        + 0.6 * (df["em"] / df["es"] - 1.0).clip(-0.08, 0.18)
        + 0.3 * (-df["r1"]).clip(-0.08, 0.12)
    )
    df["score"] = raw.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    buy_cond = (
        (df["em"] >= df["es"] * 0.98)
        & (df["rf"] > 32)
        & (df["rf"].groupby(codes, sort=False).shift(1) <= 32)
        & (df["rf"] > df["rs"])
        & (df["r5"] > -0.12)
        & ((df["ls"] > 0.008) | (df["close"] > df["open"]))
        & (df["vr"] > 0.85)
    )
    sell_cond = (
        buy_cond.groupby(codes, sort=False).shift(7, fill_value=False)
        | (df["rf"] > 58)
        | (df["close"] < df["em"])
        | (df["r1"] < -0.05)
    )
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


def _compute_panel_features(panel):
    return _build_panel_frame(panel)[2]


def _compute_panel_signals(panel):
    return _build_panel_frame(panel)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    USE_SHARED_FEATURE_PLAN = True

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(
            panel,
            lambda frame: build_bulk_rsi_signals(
                frame, fast_span=32, rsi_entry=32, rsi_exit=58, holding_period=7, sort_spec=STRATEGY_META["sort_spec"]
            ),
        )

    build_time_ok = staticmethod(build_time_ok)
