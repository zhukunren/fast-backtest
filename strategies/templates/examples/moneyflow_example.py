"""Money-flow field example for AI strategy authors."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails
from trading.signal_guardrails import preprocess_ohlcv


STRATEGY_META = {
    "sort_spec": ["-score"],
    "price_columns": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
        "net_amount",
        "net_amount_rate",
    ],
    "use_market_features": False,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}


def _moneyflow_wan(df: pd.DataFrame) -> pd.Series:
    if "net_amount" in df.columns:
        return pd.to_numeric(df["net_amount"], errors="coerce")
    if "net_mf_amount" in df.columns:
        return pd.to_numeric(df["net_mf_amount"], errors="coerce")
    return pd.Series(0.0, index=df.index)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    df = preprocess_ohlcv(df.copy())
    df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    df["ret_5"] = df["close"].pct_change(5)
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["amount"] = pd.to_numeric(df.get("amount", 0.0), errors="coerce").fillna(0.0)

    net_amount_wan = _moneyflow_wan(df).fillna(0.0)
    amount_wan = (df["amount"] / 10.0).replace(0.0, np.nan)
    if "net_amount_rate" in df.columns:
        df["net_amount_rate"] = pd.to_numeric(df["net_amount_rate"], errors="coerce")
    else:
        df["net_amount_rate"] = (net_amount_wan / amount_wan * 100.0).replace([np.inf, -np.inf], np.nan)
    df["net_amount_ma5"] = net_amount_wan.rolling(5, min_periods=5).mean()
    df["net_amount_rate_ma5"] = df["net_amount_rate"].rolling(5, min_periods=5).mean()

    raw_score = 0.8 * df["ret_5"] + 0.002 * df["net_amount_rate_ma5"] + 0.00001 * df["net_amount_ma5"]
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    buy_cond = (df["close"] > df["ma20"]) & (df["ret_5"] > 0) & (df["net_amount_rate_ma5"] > 0)
    sell_cond = (df["close"] < df["ma20"]) | (df["net_amount_rate_ma5"] < -2)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)

    return apply_guardrails(df, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
)
