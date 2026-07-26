from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest
from pydantic import ValidationError as PydanticValidationError

from core.exceptions import ValidationError
from core.models import (
    BacktestMetrics,
    PriceRecord,
    RiskControlConfig,
    SignalRecord,
    StrategySignalOutput,
    TradeRecord,
)
from core import validation


pytestmark = pytest.mark.unit


def test_signal_and_price_models_normalize_and_validate_cross_field_contracts() -> None:
    signal = SignalRecord(
        trade_date="2025-01-02",
        stock_code=" 000001.SZ ",
        direction=" BUY ",
    )
    assert signal.stock_code == "000001.SZ"
    assert signal.direction == "buy"

    price = PriceRecord(
        trade_date="2025-01-02",
        stock_code=" 000001.SZ ",
        open=10.0,
        high=11.0,
        low=9.0,
        close=10.5,
    )
    assert price.stock_code == "000001.SZ"

    with pytest.raises(PydanticValidationError, match="stock_code"):
        SignalRecord(trade_date="2025-01-02", stock_code=" ")
    with pytest.raises(PydanticValidationError, match="direction"):
        SignalRecord(trade_date="2025-01-02", stock_code="000001.SZ", direction="hold")
    with pytest.raises(PydanticValidationError, match="stock_code"):
        PriceRecord(
            trade_date="2025-01-02",
            stock_code=" ",
            open=10.0,
            high=11.0,
            low=9.0,
            close=10.0,
        )
    with pytest.raises(PydanticValidationError, match=r"high\(8.0\)"):
        PriceRecord(
            trade_date="2025-01-02",
            stock_code="000001.SZ",
            open=10.0,
            high=8.0,
            low=9.0,
            close=9.5,
        )
    for close, message in ((8.0, "必须 >= low"), (12.0, "必须 <= high")):
        with pytest.raises(PydanticValidationError, match=message):
            PriceRecord(
                trade_date="2025-01-02",
                stock_code="000001.SZ",
                open=10.0,
                high=11.0,
                low=9.0,
                close=close,
            )


def test_trade_signal_metrics_and_risk_models_cover_valid_and_invalid_boundaries() -> None:
    trade = TradeRecord(
        entry_date="2025-01-02",
        entry_price=10.0,
        exit_date="2025-01-03",
        exit_price=11.0,
        return_pct=0.1,
        hold_days=1,
    )
    assert trade.return_pct == pytest.approx(0.1)
    for changes, message in (
        ({"exit_date": "2025-01-01"}, "exit_date"),
        ({"return_pct": -1.0}, "不能低于"),
        ({"return_pct": 11.0}, "超过 1000%"),
    ):
        payload = {
            "entry_date": "2025-01-02",
            "entry_price": 10.0,
            "exit_date": "2025-01-03",
            "exit_price": 11.0,
            **changes,
        }
        with pytest.raises(PydanticValidationError, match=message):
            TradeRecord(**payload)

    output = StrategySignalOutput(
        trade_date="2025-01-02",
        stock_code=" 000001.SZ ",
        buy_signal_raw=0.5,
        sell_signal_raw=0.0,
        buy_signal=1,
        sell_signal=0,
        score=2.0,
    )
    assert output.stock_code == "000001.SZ"
    assert output.model_dump()["score"] == 2.0
    for field, value, message in (
        ("stock_code", "", "stock_code"),
        ("buy_signal_raw", 1.1, "信号强度"),
        ("sell_signal_raw", -0.1, "信号强度"),
        ("buy_signal", 2, "信号标志"),
        ("sell_signal", -1, "信号标志"),
    ):
        payload = output.model_dump()
        payload[field] = value
        with pytest.raises(PydanticValidationError, match=message):
            StrategySignalOutput(**payload)

    metrics = BacktestMetrics(cumulative_return=0.2, max_drawdown=-0.1, win_rate=0.5)
    assert metrics.trade_count == 0
    with pytest.raises(PydanticValidationError, match="win_rate"):
        BacktestMetrics(cumulative_return=0.2, max_drawdown=-0.1, win_rate=1.1)

    assert RiskControlConfig().lock_drawdown == pytest.approx(0.3)
    with pytest.raises(PydanticValidationError, match="danger_drawdown"):
        RiskControlConfig(warn_drawdown=0.2, danger_drawdown=0.2, lock_drawdown=0.3)
    with pytest.raises(PydanticValidationError, match="lock_drawdown"):
        RiskControlConfig(warn_drawdown=0.1, danger_drawdown=0.2, lock_drawdown=0.2)


def test_validation_settings_respect_env_config_defaults_and_aliases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PYDANTIC_VALIDATE", raising=False)
    monkeypatch.delenv("PYDANTIC_VALIDATE_SAMPLE", raising=False)
    cfg = SimpleNamespace(
        run=SimpleNamespace(pydantic_validate=True, pydantic_validate_sample=7)
    )
    assert validation._get_settings(cfg) == validation.ValidationSettings(True, 7)
    assert validation._get_settings() == validation.ValidationSettings(False, 0)

    for raw in ("1", "true", "yes", "y", "on"):
        monkeypatch.setenv("PYDANTIC_VALIDATE", raw)
        assert validation._get_settings().enabled is True
    for raw in ("0", "false", "no", "n", "off"):
        monkeypatch.setenv("PYDANTIC_VALIDATE", raw)
        assert validation._get_settings().enabled is False

    monkeypatch.setenv("PYDANTIC_VALIDATE", "unknown")
    monkeypatch.setenv("PYDANTIC_VALIDATE_SAMPLE", "bad")
    assert validation._get_settings() == validation.ValidationSettings(False, 0)
    monkeypatch.setenv("PYDANTIC_VALIDATE_SAMPLE", "")
    assert validation._get_settings().sample_size == 0
    monkeypatch.setenv("PYDANTIC_VALIDATE_SAMPLE", "3")
    assert validation._get_settings().sample_size == 3


def test_validation_wrappers_are_lazy_sampled_and_translate_row_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    validation.clear_validation_cache()
    monkeypatch.setenv("PYDANTIC_VALIDATE", "0")
    validation.maybe_validate_signal_frame(pd.DataFrame([{"bad": "row"}]))
    assert validation._MODEL_CLS_CACHE == {}

    monkeypatch.setenv("PYDANTIC_VALIDATE", "1")
    monkeypatch.setenv("PYDANTIC_VALIDATE_SAMPLE", "2")
    signal_frame = pd.DataFrame(
        [
            {"trade_date": "2025-01-02", "stock_code": "000001.SZ", "direction": "buy"},
            {"trade_date": "2025-01-03", "stock_code": "", "direction": "buy"},
            {"trade_date": "2025-01-06", "stock_code": "000001.SZ", "direction": "sell"},
        ]
    )
    validation.maybe_validate_signal_frame(signal_frame, source="sampled-signals")
    monkeypatch.setenv("PYDANTIC_VALIDATE_SAMPLE", "0")
    with pytest.raises(ValidationError, match="sampled-signals.*row=1") as error:
        validation.maybe_validate_signal_frame(signal_frame, source="sampled-signals")
    assert error.value.errors

    price_frame = pd.DataFrame(
        [
            {
                "trade_date": "2025-01-02",
                "stock_code": "000001.SZ",
                "open": 10.0,
                "high": 11.0,
                "low": 9.0,
                "close": 12.0,
            }
        ]
    )
    with pytest.raises(ValidationError, match="prices.*row=0"):
        validation.maybe_validate_price_frame(price_frame, source="prices")


def test_trade_and_metrics_wrappers_handle_empty_valid_and_invalid_payloads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYDANTIC_VALIDATE", "1")
    validation.maybe_validate_trade_records(pd.DataFrame())
    validation.maybe_validate_trade_records(None)

    trades = pd.DataFrame(
        [
            {
                "买入日": "2025-01-02",
                "买入价": 10.0,
                "卖出日": "2025-01-03",
                "卖出价": 11.0,
                "盈亏": 0.1,
                "持仓日": 1,
                "买入原因": "entry",
                "卖出原因": "exit",
            }
        ]
    )
    validation.maybe_validate_trade_records(trades)
    with pytest.raises(ValidationError, match="metrics"):
        validation.maybe_validate_metrics(
            {"cumulative_return": 0.1, "max_drawdown": -0.1, "win_rate": 2.0},
            source="metrics",
        )


def test_validation_cache_and_sampling_edge_cases() -> None:
    frame = pd.DataFrame({"value": range(5)})
    assert validation._sample_frame(frame, 0) is frame
    assert validation._sample_frame(frame, 5) is frame
    assert validation._sample_frame(frame, 1)["value"].tolist() == [4]
    assert validation._sample_frame(frame, 2)["value"].tolist() == [0, 4]

    validation.clear_validation_cache()
    first = validation._get_model_cls("SignalRecord")
    second = validation._get_model_cls("SignalRecord")
    assert first is second
    assert validation._get_pydantic_validation_error_cls() is PydanticValidationError
    assert validation._get_pydantic_validation_error_cls() is PydanticValidationError
    validation.clear_validation_cache()
