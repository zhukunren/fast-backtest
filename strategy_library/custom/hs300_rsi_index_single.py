from __future__ import annotations

import pandas as pd

from strategies.api import BaseStrategy
from strategies.api import PlanOutputBoundaries
from strategies.api import finalize_signals
from strategy_library.builtin.common import preprocess_ohlcv
from strategies.api import validate_sort_spec_columns


SINGLE_SIGNAL_INPUT_FIELDS = (
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
)
SINGLE_SIGNAL_OUTPUT_FIELDS = (
    "rsi",
    "ma60",
    "bull_div",
    "bear_div",
    "signal",
    "position",
    "score",
    "buy_signal_raw",
    "sell_signal_raw",
    "buy_signal",
    "sell_signal",
    "direction",
)
PLAN_OUTPUT_BOUNDARIES = PlanOutputBoundaries(
    feature=(
        "rsi",
        "ma60",
        "bull_div",
        "bear_div",
        "signal",
        "position",
        "score",
    ),
    raw_signal=("buy_signal_raw", "sell_signal_raw"),
)


class Strategy(BaseStrategy):
    SINGLE_SIGNAL_INPUT_FIELDS = SINGLE_SIGNAL_INPUT_FIELDS
    SINGLE_SIGNAL_OUTPUT_FIELDS = SINGLE_SIGNAL_OUTPUT_FIELDS
    PLAN_OUTPUT_BOUNDARIES = PLAN_OUTPUT_BOUNDARIES
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "single",
        "top_n": 1,
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
        "risk_control": {
            "enable_nv": False,
            "enable_dd": False,
            "warn_dd": -0.05,
            "danger_dd": -0.08,
            "lock_dd": -0.12,
            "nv_ratio_normal": 1.0,
            "nv_ratio_warning": 0.8,
            "nv_ratio_danger": 0.5,
            "nv_ratio_clear": 0.3,
            "dd_ratio_normal": 1.0,
            "dd_ratio_warning": 0.8,
            "dd_ratio_danger": 0.5,
            "dd_ratio_lock": 0.3,
        },
    }

    def build_single_signals(self, df: pd.DataFrame) -> pd.DataFrame:
        df = preprocess_ohlcv(df.copy())
        df = df.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

        period = 14
        oversold = 30
        overbought = 70
        ma_long = 60

        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        df["rsi"] = 100 - (100 / (1 + rs))

        df["ma60"] = df["close"].rolling(window=ma_long).mean()
        df["bull_div"] = 0
        df["bear_div"] = 0

        for i in range(30, len(df) - 10):
            recent_low = df["low"].iloc[i - 20:i].min()
            recent_rsi_low = df["rsi"].iloc[i - 20:i].min()
            if df["low"].iloc[i] < recent_low and df["rsi"].iloc[i] > recent_rsi_low:
                df.loc[df.index[i], "bull_div"] = 1

            recent_high = df["high"].iloc[i - 20:i].max()
            recent_rsi_high = df["rsi"].iloc[i - 20:i].max()
            if df["high"].iloc[i] > recent_high and df["rsi"].iloc[i] < recent_rsi_high:
                df.loc[df.index[i], "bear_div"] = 1

        df["signal"] = 0
        df["position"] = 0

        position = 0
        for i in range(ma_long, len(df)):
            if df["close"].iloc[i] > df["ma60"].iloc[i]:
                if position == 0 and (df["rsi"].iloc[i] < oversold or df["bull_div"].iloc[i] == 1):
                    position = 1
                    df.loc[df.index[i], "signal"] = 1
                elif position == 1 and (df["rsi"].iloc[i] > overbought or df["bear_div"].iloc[i] == 1):
                    position = 0
                    df.loc[df.index[i], "signal"] = -1
            else:
                if position == 1:
                    position = 0
                    df.loc[df.index[i], "signal"] = -1

            df.loc[df.index[i], "position"] = position

        buy_cond = df["signal"].eq(1).fillna(False)
        sell_cond = df["signal"].eq(-1).fillna(False)

        # Framework-only inert ranking field; single-index backtest does not use it.
        df["score"] = 0.0
        df = finalize_signals(df, buy_cond, sell_cond)
        validate_sort_spec_columns(df, self.STRATEGY_META.get("sort_spec"))
        return df
