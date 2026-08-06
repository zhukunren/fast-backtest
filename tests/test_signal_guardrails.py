from __future__ import annotations

import pandas as pd
import pytest

from strategies.api import apply_guardrails, finalize_signals


pytestmark = pytest.mark.unit


def _frame(rows: int = 3) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-02", periods=rows),
            "stock_code": ["300001.SZ"] * rows,
            "open": [10.0, 12.0, 12.5][:rows],
            "high": [10.2, 12.2, 12.7][:rows],
            "low": [9.8, 11.8, 12.3][:rows],
            "close": [10.0, 12.0, 12.5][:rows],
            "volume": [1000.0, 1100.0, 1200.0][:rows],
        }
    )


def test_finalize_signals_emits_raw_intent_without_next_bar_tradability() -> None:
    frame = _frame(2)
    out = finalize_signals(
        frame,
        pd.Series([True, False], index=frame.index),
        pd.Series([False, False], index=frame.index),
    )

    assert out["buy_signal_raw"].tolist() == [True, False]
    assert out["buy_signal"].tolist() == [True, False]
    assert out["direction"].tolist() == ["buy", ""]
    assert "next_up_limit_ok" not in out.columns


def test_finalize_signals_rejects_string_boole() -> None:
    frame = _frame(2)

    with pytest.raises(ValueError, match="boolean-compatible"):
        finalize_signals(
            frame,
            pd.Series(["False", "False"], index=frame.index),
            pd.Series(False, index=frame.index),
        )


def test_finalize_signals_rejects_misaligned_index() -> None:
    frame = _frame(2)

    with pytest.raises(ValueError, match="index must exactly match"):
        finalize_signals(
            frame,
            pd.Series([True, False], index=[10, 11]),
            pd.Series(False, index=frame.index),
        )


def test_finalize_signals_accepts_boolean_compatible_numeric_and_null_values() -> None:
    frame = _frame(3)
    out = finalize_signals(
        frame,
        pd.Series([1, 0, None], index=frame.index, dtype=object),
        pd.Series([0.0, 1.0, float("nan")], index=frame.index),
    )

    assert out["buy_signal_raw"].tolist() == [True, False, False]
    assert out["sell_signal_raw"].tolist() == [False, True, False]
    assert out["direction"].tolist() == ["buy", "sell", ""]


@pytest.mark.parametrize("invalid_score", [float("nan"), float("inf"), float("-inf")])
def test_apply_guardrails_rejects_non_finite_buy_candidate_sort_values(
    invalid_score: float,
) -> None:
    frame = _frame(2)
    frame["score"] = [invalid_score, 1.0]

    with pytest.raises(ValueError, match="finite real numbers"):
        apply_guardrails(
            frame,
            pd.Series([True, False], index=frame.index),
            pd.Series(False, index=frame.index),
            ["-score"],
        )


@pytest.mark.parametrize("invalid_score", [True, "1.0"])
def test_apply_guardrails_rejects_non_numeric_buy_candidate_sort_values(
    invalid_score: object,
) -> None:
    frame = _frame(1)
    frame["score"] = [invalid_score]

    with pytest.raises(ValueError, match="finite real numbers"):
        apply_guardrails(
            frame,
            pd.Series(True, index=frame.index),
            pd.Series(False, index=frame.index),
            ["-score"],
        )


def test_apply_guardrails_only_validates_sort_values_on_buy_candidates() -> None:
    frame = _frame(2)
    frame["score"] = [float("nan"), 1.0]

    buy_raw, sell_raw, out = apply_guardrails(
        frame,
        pd.Series([False, True], index=frame.index),
        pd.Series(False, index=frame.index),
        ["-score"],
    )

    assert buy_raw.tolist() == [False, True]
    assert sell_raw.tolist() == [False, False]
    assert out is frame
    assert not {"direction", "buy_signal_raw", "sell_signal_raw"} & set(out.columns)


def test_apply_guardrails_rejects_stock_code_as_sort_priority() -> None:
    frame = _frame(1)

    with pytest.raises(ValueError, match="finite real numbers"):
        apply_guardrails(
            frame,
            pd.Series(True, index=frame.index),
            pd.Series(False, index=frame.index),
            ["stock_code"],
        )
