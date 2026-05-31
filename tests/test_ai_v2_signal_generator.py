from __future__ import annotations

import pytest

from ai.v2_signal_generator import (
    V2SignalGenerator,
    extract_signal_strategy_code,
    validate_signal_strategy_code,
)


pytestmark = pytest.mark.unit


class DummyLLMClient:
    def __init__(self, response: str) -> None:
        self.response = response
        self.messages = None

    def chat(self, messages, *, temperature=0.2, max_tokens=3000):
        self.messages = messages
        return self.response


VALID_CODE = """
from __future__ import annotations

import numpy as np
import pandas as pd

STRATEGY_META = {"sort_spec": ["-score"], "portfolio_num_j": 2, "portfolio_num_i": 2}

def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    grouped = panel.groupby("stock_code", sort=False)
    panel["ma5"] = grouped["close"].transform(lambda s: s.rolling(5, min_periods=5).mean())
    panel["ma10"] = grouped["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    panel["volume_rank_pct"] = panel.groupby("trade_date", sort=False)["volume"].rank(
        ascending=False, pct=True, method="min"
    )
    return panel

def build_v2_signals(panel: pd.DataFrame) -> pd.DataFrame:
    panel = build_panel_features(panel)
    buy = (panel["ma5"] > panel["ma10"]) & (panel["volume_rank_pct"] <= 0.20)
    sell = panel.groupby("stock_code", sort=False)["ma5"].shift(5).notna() & (panel["ma5"] < panel["ma10"])
    events = panel.loc[buy | sell, ["trade_date", "stock_code", "close", "volume_rank_pct"]].copy()
    events["side"] = np.where(buy.loc[events.index], "long", "exit_long")
    events["score"] = (1.0 - events["volume_rank_pct"]).fillna(0.0)
    return events[["trade_date", "stock_code", "side", "score", "close"]]
"""


def test_extract_signal_strategy_code_accepts_python_fence() -> None:
    assert extract_signal_strategy_code(f"```python\n{VALID_CODE}\n```").startswith("from __future__")


def test_v2_signal_generator_returns_validated_code() -> None:
    client = DummyLLMClient(VALID_CODE)
    result = V2SignalGenerator(client).generate("MA5>MA10 且成交量排名前20%买入。")

    assert "build_v2_signals" in result["code"]
    assert client.messages is not None
    assert "build_v2_signals" in client.messages[1]["content"]


def test_validate_signal_strategy_code_rejects_future_shift() -> None:
    bad = VALID_CODE.replace('.shift(5).notna()', '.shift(-1).notna()')

    with pytest.raises(ValueError, match="future_leak"):
        validate_signal_strategy_code(bad)


def test_validate_signal_strategy_code_rejects_trade_function() -> None:
    bad = VALID_CODE + "\ndef trade_function(df):\n    return df\n"

    with pytest.raises(ValueError, match="trade_function"):
        validate_signal_strategy_code(bad)


def test_validate_signal_strategy_code_rejects_unsafe_import() -> None:
    bad = VALID_CODE + "\nimport os\n"

    with pytest.raises(ValueError, match="unsafe_import"):
        validate_signal_strategy_code(bad)
