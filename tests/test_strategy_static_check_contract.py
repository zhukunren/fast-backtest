from __future__ import annotations

import pytest

from tools import strategy_static_check


pytestmark = pytest.mark.unit


def test_strategy_static_check_warns_for_legacy_private_signal_writer() -> None:
    source = """
def _finalize_panel_signals(df, buy_cond, sell_cond):
    df["buy_signal_raw"] = buy_cond
    df["direction"] = ""
    next_open = df["open"].shift(-1)
    return df

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    return _finalize_panel_signals(df, df["close"] > df["open"], False)
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert any(issue["code"] == "legacy_standard_signal_write" for issue in report["issues"])
    assert any(issue["code"] == "future_data_shift" for issue in report["issues"])
