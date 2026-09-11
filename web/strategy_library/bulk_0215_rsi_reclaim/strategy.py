from __future__ import annotations
from strategies.api import resolve_backtest_window
from data.timing_readers import (
    read_index_for_timing,
)

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from strategies.api import BaseStrategy
from strategies.api import compute_feature_batch, compute_signal_batch
import numpy as np
import pandas as pd
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_required_columns
from strategies.api import apply_guardrails
from web.strategy_features.profiles import (
    build_bulk_rsi_signals,
    make_bulk_rsi_feature_graph,
)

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
    kernel_id="bulk_0215_rsi_reclaim_native_features",
    fast_span=32,
    slow_span=52,
    rsi_long=24,
    volume_window=14,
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
        return compute_feature_batch(
            panel,
            _compute_panel_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(
            panel,
            lambda frame: build_bulk_rsi_signals(
                frame,
                fast_span=32,
                rsi_entry=32,
                rsi_exit=58,
                holding_period=7,
                sort_spec=STRATEGY_META["sort_spec"],
            ),
        )

    build_time_ok = staticmethod(build_time_ok)
