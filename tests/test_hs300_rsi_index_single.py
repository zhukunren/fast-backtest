from __future__ import annotations

import numpy as np
import pandas as pd

from strategy_library.custom.hs300_rsi_index_single import Strategy


def _original_rsi_strategy(
    df: pd.DataFrame,
    period: int = 14,
    oversold: int = 30,
    overbought: int = 70,
    ma_long: int = 60,
) -> pd.DataFrame:
    data = df.copy()

    delta = data["close"].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    data["rsi"] = 100 - (100 / (1 + rs))

    data["ma60"] = data["close"].rolling(window=ma_long).mean()
    data["bull_div"] = 0
    data["bear_div"] = 0

    for i in range(30, len(data) - 10):
        recent_low = data["low"].iloc[i - 20:i].min()
        recent_rsi_low = data["rsi"].iloc[i - 20:i].min()
        if data["low"].iloc[i] < recent_low and data["rsi"].iloc[i] > recent_rsi_low:
            data.loc[data.index[i], "bull_div"] = 1

        recent_high = data["high"].iloc[i - 20:i].max()
        recent_rsi_high = data["rsi"].iloc[i - 20:i].max()
        if data["high"].iloc[i] > recent_high and data["rsi"].iloc[i] < recent_rsi_high:
            data.loc[data.index[i], "bear_div"] = 1

    data["signal"] = 0
    data["position"] = 0
    position = 0

    for i in range(ma_long, len(data)):
        if data["close"].iloc[i] > data["ma60"].iloc[i]:
            if position == 0 and (data["rsi"].iloc[i] < oversold or data["bull_div"].iloc[i] == 1):
                position = 1
                data.loc[data.index[i], "signal"] = 1
            elif position == 1 and (data["rsi"].iloc[i] > overbought or data["bear_div"].iloc[i] == 1):
                position = 0
                data.loc[data.index[i], "signal"] = -1
        else:
            if position == 1:
                position = 0
                data.loc[data.index[i], "signal"] = -1

        data.loc[data.index[i], "position"] = position

    return data


def test_hs300_rsi_index_single_matches_original_script_logic() -> None:
    idx = pd.date_range("2024-01-02", periods=160, freq="B")
    base = np.linspace(100.0, 120.0, len(idx))
    wave = np.sin(np.linspace(0.0, 12.0 * np.pi, len(idx))) * 4.5
    shock = np.zeros(len(idx))
    shock[48] = -8.0
    shock[49] = -4.0
    shock[50] = -1.0
    shock[87] = 6.0
    shock[88] = 8.0
    shock[89] = 3.0
    close = base + wave + shock
    open_ = close + np.cos(np.linspace(0.0, 9.0 * np.pi, len(idx))) * 0.4
    high = np.maximum(open_, close) + 0.8
    low = np.minimum(open_, close) - 0.9

    raw_df = pd.DataFrame(
        {
            "trade_date": idx,
            "stock_code": "000300.SH",
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": np.full(len(idx), 1_000_000.0),
        }
    )

    expected = _original_rsi_strategy(raw_df)
    actual = Strategy().build_single_signals(raw_df)

    for col in ("rsi", "ma60"):
        np.testing.assert_allclose(
            actual[col].to_numpy(dtype="float64"),
            expected[col].to_numpy(dtype="float64"),
            equal_nan=True,
        )
    for col in ("bull_div", "bear_div", "signal", "position"):
        assert actual[col].tolist() == expected[col].tolist()
    assert actual["buy_signal_raw"].tolist() == expected["signal"].eq(1).tolist()
    assert actual["sell_signal_raw"].tolist() == expected["signal"].eq(-1).tolist()
