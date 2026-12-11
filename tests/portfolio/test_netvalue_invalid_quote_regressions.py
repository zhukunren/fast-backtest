from __future__ import annotations

from contextlib import contextmanager

import numpy as np
import pandas as pd
import pytest

from backtest.netvalue.cash_execution import build_last_valid_mark_prices, last_valid_mark_price
from backtest.netvalue.cash_quotes import build_cash_quote_resolver
from backtest.netvalue.positions import (
    add_position_and_returns,
    add_position_and_returns_close,
    add_position_and_returns_close_jit,
    build_position_and_returns_cash_result,
)
from config import get_config
from core.contracts.execution import ExecutionPolicy, get_execution_policy
from tests.support import temporary_env
from tests.support.panel_native_fixtures import make_quote_store

pytestmark = pytest.mark.unit


@contextmanager
def _with_env(**overrides: str):
    defaults = {
        "RUN_QUIET": "1",
        "CLEAR_OUTPUTS": "0",
        "PORTFOLIO_ENGINE": "slot",
        "PORTFOLIO_LOT_SIZE": "1",
        "PORTFOLIO_ALLOW_PARTIAL_FILL": "1",
        "PORTFOLIO_CASH_BUFFER_PCT": "0",
        "PORTFOLIO_INITIAL_CAPITAL": "100",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT": "1",
        "PORTFOLIO_MAX_GROSS_EXPOSURE": "1",
        "TC_ENABLE": "0",
        "TC_NO_TRADE_DAY": "0",
        "TC_LIMIT_ENABLE": "0",
        "TC_VOLUME_LIMIT": "0",
        "TC_REQUIRE_NEXT_BAR": "0",
        "EXEC_BUY_TIMING": "next_open",
        "EXEC_SELL_TIMING": "signal_close",
        "EXEC_SHIFT_T1": "0",
        "EXEC_ALLOW_INTRADAY": "0",
        "STATE_MACHINE_JIT": "0",
        "NET_VALUE_JIT": "0",
    }
    defaults.update({key: str(value) for key, value in overrides.items()})
    with temporary_env(defaults):
        yield


def _cash_frame(*, closes: list[float], opens: list[float], directions: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-01", periods=len(closes), freq="D"),
            "stock_code": ["AAA.SZ"] * len(closes),
            "open": opens,
            "high": [
                max(open_price, close_price) if np.isfinite(close_price) else open_price
                for open_price, close_price in zip(opens, closes)
            ],
            "low": [
                min(open_price, close_price) if np.isfinite(close_price) else open_price
                for open_price, close_price in zip(opens, closes)
            ],
            "close": closes,
            "volume": [1000.0] * len(closes),
            "direction": directions,
        }
    )


@pytest.mark.parametrize("invalid_close", [0.0, -1.0, np.nan], ids=["zero", "negative", "nan"])
def test_slot_invalid_signal_close_sell_keeps_holding_until_valid_next_open(invalid_close: float) -> None:
    with _with_env(EXEC_SELL_TIMING="signal_close"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        result = build_position_and_returns_cash_result(
            _cash_frame(
                opens=[10.0, 10.0, 11.0, 12.0, 12.0],
                closes=[10.0, 10.0, invalid_close, 12.0, 12.0],
                directions=["buy", "", "sell", "", ""],
            ),
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
        )

    out = result.frame
    sell_fills = result.fills_df[result.fills_df["side"] == "sell"]
    assert int(out["shares"].iloc[2]) == 10
    assert pd.isna(out["sell_price"].iloc[2])
    assert int(out["shares"].iloc[3]) == 0
    assert float(out["sell_price"].iloc[3]) == pytest.approx(12.0)
    assert sell_fills["price"].tolist() == pytest.approx([12.0])
    assert (sell_fills["price"] > 0).all()
    assert "invalid_price" in result.orders_df["reason"].tolist()


@pytest.mark.parametrize("invalid_close", [0.0, -1.0, np.nan], ids=["zero", "negative", "nan"])
def test_slot_invalid_window_close_marks_to_last_valid_price_without_forced_sale(invalid_close: float) -> None:
    with _with_env(EXEC_SELL_TIMING="next_open"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        result = build_position_and_returns_cash_result(
            _cash_frame(
                opens=[10.0, 10.0, 12.0, 13.0], closes=[10.0, 10.0, 12.0, invalid_close], directions=["buy", "", "", ""]
            ),
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
        )

    out = result.frame
    assert int(out["shares"].iloc[-1]) == 10
    assert int(out["position"].iloc[-1]) == 1
    assert pd.isna(out["sell_price"].iloc[-1])
    assert float(out["position_value_abs"].iloc[-1]) == pytest.approx(120.0)
    assert float(out["equity"].iloc[-1]) == pytest.approx(120.0)
    assert float(out["net_value"].iloc[-1]) == pytest.approx(1.2)
    assert result.fills_df[result.fills_df["side"] == "sell"].empty
    assert result.orders_df[result.orders_df["side"] == "sell"].empty


@pytest.mark.parametrize("invalid_open", [0.0, -1.0, np.nan], ids=["zero", "negative", "nan"])
def test_slot_invalid_buy_price_never_creates_a_fill(invalid_open: float) -> None:
    with _with_env():
        cfg = get_config()
        policy = get_execution_policy(cfg)
        result = build_position_and_returns_cash_result(
            _cash_frame(opens=[10.0, invalid_open, 12.0], closes=[10.0, 11.0, 12.0], directions=["buy", "", ""]),
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
        )

    assert (result.frame["shares"] == 0).all()
    assert result.fills_df.empty
    order = result.orders_df.iloc[0]
    assert order["side"] == "buy"
    assert order["status"] == "skipped"
    assert order["reason"] == "invalid_price"


def test_slot_missing_first_close_does_not_mark_a_position_from_its_open() -> None:
    with _with_env():
        cfg = get_config()
        policy = get_execution_policy(cfg)
        result = build_position_and_returns_cash_result(
            _cash_frame(opens=[10.0, 10.0, 12.0], closes=[10.0, np.nan, 12.0], directions=["buy", "", ""]),
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
        )

    out = result.frame
    assert int(out["shares"].iloc[1]) == 10
    assert float(out["position_value_abs"].iloc[1]) == pytest.approx(100.0)
    assert float(out["equity"].iloc[1]) == pytest.approx(100.0)


def test_first_valid_open_seeds_marks_when_no_close_is_available() -> None:
    opens = np.asarray([10.0, 11.0])
    closes = np.asarray([np.nan, np.nan])

    assert build_last_valid_mark_prices(opens, closes).tolist() == pytest.approx([10.0, 10.0])
    assert last_valid_mark_price(opens, closes) == pytest.approx(10.0)


def test_marks_reset_on_each_stock_change_and_retain_first_open_until_close() -> None:
    opens = np.array([np.nan, 10, 20, 22, 27, np.nan, 11, np.inf, 44])
    closes = np.array([np.inf, np.nan, 0, 30, np.nan, np.nan, np.nan, 40, np.nan])
    codes = np.array(["A", "A", "A", "A", "A", "B", "B", "A", "A"])
    expected = [np.nan, 10, 10, 30, 30, np.nan, 11, 40, 40]
    np.testing.assert_array_equal(build_last_valid_mark_prices(opens, closes, stock_codes=codes), expected)
    np.testing.assert_array_equal(
        build_last_valid_mark_prices(opens.astype(object), closes.astype(object), stock_codes=codes), expected
    )


def test_slot_and_legacy_keep_a_finite_mark_after_next_open_buy_without_close() -> None:
    frame = _cash_frame(opens=[10.0, 11.0], closes=[np.nan, np.nan], directions=["buy", ""])
    policy = ExecutionPolicy(buy_timing="next_open", sell_timing="next_open", shift_t1_sell=False, allow_intraday=False)

    with _with_env(PORTFOLIO_ENGINE="slot"):
        cfg = get_config()
        slot_out = build_position_and_returns_cash_result(
            frame, initial_capital=100.0, execution_policy=policy, cfg=cfg
        ).frame
        legacy_out = add_position_and_returns(frame, execution_policy=policy, cfg=cfg)

    assert int(slot_out["shares"].iloc[-1]) > 0
    assert np.isfinite(float(slot_out["equity"].iloc[-1]))
    assert np.isfinite(float(slot_out["net_value"].iloc[-1]))
    assert np.isfinite(float(legacy_out["daily_return"].iloc[-1]))
    assert np.isfinite(float(legacy_out["net_value"].iloc[-1]))


def test_cash_accounting_publishes_its_valuation_mark_for_shadow_ledgers() -> None:
    policy = ExecutionPolicy(buy_timing="next_open", sell_timing="next_open", shift_t1_sell=False, allow_intraday=False)
    with _with_env(PORTFOLIO_ENGINE="slot"):
        cfg = get_config()
        out = build_position_and_returns_cash_result(
            _cash_frame(opens=[10.0, 20.0], closes=[10.0, np.nan], directions=["buy", ""]),
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
        ).frame

    assert int(out["shares"].iloc[-1]) == 5
    assert float(out["mark_price"].iloc[-1]) == pytest.approx(10.0)
    assert float(out["position_value_abs"].iloc[-1]) == pytest.approx(50.0)


def test_slot_cash_prefers_frame_pre_close_on_adjustment_day() -> None:
    with _with_env(TC_LIMIT_ENABLE="1"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        frame = _cash_frame(opens=[20.0, 11.0, 10.0], closes=[20.0, 11.0, 10.0], directions=["buy", "", ""])
        frame["pre_close"] = [float("nan"), 10.0, 11.0]
        result = build_position_and_returns_cash_result(frame, initial_capital=100.0, execution_policy=policy, cfg=cfg)

    assert result.fills_df.empty
    assert result.orders_df["status"].tolist() == ["skipped"]
    assert result.orders_df["reason"].tolist() == ["limit_locked"]


def test_slot_cash_resolver_pre_close_overrides_scheduled_adjustment_day_quote() -> None:
    with _with_env(TC_LIMIT_ENABLE="1"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        frame = _cash_frame(opens=[20.0, 20.0, 10.0], closes=[20.0, 20.0, 10.0], directions=["buy", "", ""])
        held_quotes = _cash_frame(opens=[20.0, 11.0, 10.0], closes=[20.0, 11.0, 10.0], directions=["buy", "", ""])
        held_quotes["pre_close"] = [float("nan"), 10.0, 11.0]
        result = build_position_and_returns_cash_result(
            frame,
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
            quote_store=make_quote_store({"AAA.SZ": held_quotes}),
        )

    assert result.fills_df.empty
    assert result.orders_df["status"].tolist() == ["skipped"]
    assert result.orders_df["reason"].tolist() == ["limit_locked"]


@pytest.mark.parametrize("invalid_open", [0.0, -1.0, np.nan], ids=["zero", "negative", "nan"])
def test_legacy_next_open_exit_waits_for_valid_open(invalid_open: float) -> None:
    policy = ExecutionPolicy(buy_timing="next_open", sell_timing="next_open", shift_t1_sell=False, allow_intraday=False)
    with _with_env(PORTFOLIO_ENGINE="legacy"):
        cfg = get_config()
        frame = pd.DataFrame(
            {
                "trade_date": pd.date_range("2024-01-01", periods=5, freq="D"),
                "open": [10.0, 10.0, 12.0, invalid_open, 14.0],
                "close": [10.0, 10.0, 12.0, 13.0, 14.0],
                "direction": ["buy", "", "sell", "", ""],
            }
        )
        out = add_position_and_returns(frame, execution_policy=policy, cfg=cfg)

    assert int(out["position"].iloc[3]) == 1
    assert pd.isna(out["sell_price"].iloc[3])
    assert int(out["position"].iloc[4]) == 0
    assert float(out["sell_price"].iloc[4]) == pytest.approx(14.0)
    assert (pd.to_numeric(out["sell_price"], errors="coerce").dropna() > 0).all()


@pytest.mark.parametrize("invalid_close", [0.0, -1.0, np.nan], ids=["zero", "negative", "nan"])
def test_legacy_signal_close_invalid_exit_retries_at_next_open_and_jit_matches(invalid_close: float) -> None:
    policy = ExecutionPolicy(
        buy_timing="next_open", sell_timing="signal_close", shift_t1_sell=False, allow_intraday=False
    )
    with _with_env(PORTFOLIO_ENGINE="legacy"):
        cfg = get_config()
        frame = pd.DataFrame(
            {
                "trade_date": pd.date_range("2024-01-01", periods=4, freq="D"),
                "open": [10.0, 10.0, 11.0, 13.0],
                "close": [10.0, 10.0, invalid_close, 12.0],
                "direction": ["buy", "", "sell", ""],
            }
        )
        out = add_position_and_returns_close(frame, execution_policy=policy, apply_costs=False, cfg=cfg)
        try:
            jit_out = add_position_and_returns_close_jit(frame, cfg=cfg)
        except Exception as exc:  # pragma: no cover - depends on optional numba
            pytest.skip(f"numba unavailable: {exc}")

    assert int(out["position"].iloc[2]) == 1
    assert pd.isna(out["sell_price"].iloc[2])
    assert int(out["position"].iloc[3]) == 0
    assert float(out["sell_price"].iloc[3]) == pytest.approx(13.0)
    assert jit_out["position"].tolist() == out["position"].tolist()
    assert jit_out["sell_price"].tolist() == pytest.approx(out["sell_price"].tolist(), nan_ok=True)
    assert jit_out["net_value"].tolist() == pytest.approx(out["net_value"].tolist(), nan_ok=True)


@pytest.mark.parametrize("require_pre_close", [False, True])
def test_scheduled_quote_batch_matches_scalar_for_missing_and_stale_sessions(require_pre_close) -> None:
    from backtest.netvalue.cash_quotes import _IndexedCashQuoteResolver
    from core.constants import FLOAT_TOLERANCE
    from core.panel_native import PricePanel

    panel = PricePanel.from_frame(
        pd.DataFrame(
            {
                "stock_code": ["AAA", "AAA", "BBB"],
                "trade_date": pd.to_datetime(["2025-01-02", "2025-01-06", "2025-01-03"]),
                "open": [10.0, 12.0, 20.0],
                "close": [10.0, np.nan, 20.0],
                "high": [11.0, 13.0, 21.0],
                "low": [9.0, 11.0, 19.0],
                "pre_close": [9.0, np.nan, np.nan],
                "up_limit": [11.0, np.nan, 22.0],
                "down_limit": [8.0, np.nan, 18.0],
            }
        )
    )
    resolver = _IndexedCashQuoteResolver(panel.quote_store(), require_pre_close=require_pre_close)
    codes = np.array(["AAA", "BBB", "AAA", "AAA", "AAA", "CCC", "", "BBB"], dtype=object)
    dates = pd.to_datetime(
        ["2025-01-01", "2025-01-03", "2025-01-02", "2025-01-03", "2025-01-06", "2025-01-03", "2025-01-03", None]
    )
    base = np.arange(1, len(codes) + 1, dtype=float)
    expected = (base.copy(), base.copy(), base.copy())
    for index, (code, day) in enumerate(zip(codes, dates, strict=True)):
        quote = resolver(code, day.strftime("%Y-%m-%d")) if code and not pd.isna(day) else None
        if quote is not None:
            previous = quote.previous_close
            if np.isfinite(previous) and previous > FLOAT_TOLERANCE:
                expected[0][index] = previous
            elif require_pre_close:
                expected[0][index] = np.nan
            expected[1][index], expected[2][index] = quote.up_limit, quote.down_limit
    batch = resolver.scheduled_columns(codes, dates.to_numpy(), base, base, base, require_pre_close=require_pre_close)
    for actual, reference in zip(batch, expected, strict=True):
        np.testing.assert_array_equal(actual, reference)
        assert not np.shares_memory(actual, base)


def test_quote_store_stale_quote_uses_the_last_valid_close() -> None:
    quote_store = make_quote_store(
        {
            "AAA.SZ": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02"]),
                    "open": [10.0, 11.0],
                    "high": [10.0, 11.0],
                    "low": [10.0, 11.0],
                    "close": [10.0, 0.0],
                    "volume": [1000.0, 1000.0],
                }
            )
        }
    )

    resolver = build_cash_quote_resolver(quote_store)
    assert resolver is not None
    quote = resolver("AAA.SZ", "2024-01-03")

    assert quote is not None
    assert not quote.tradable
    assert quote.open == quote.high == quote.low == quote.close == pytest.approx(10.0)
