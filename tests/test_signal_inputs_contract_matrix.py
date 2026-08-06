from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.signal import inputs
from core.exceptions import DataValidationError


pytestmark = pytest.mark.unit


def test_get_trade_days_requires_cfg_uses_exchange_and_rejects_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(DataValidationError, match="显式传入 cfg"):
        inputs.get_trade_days("20240101", "20240102")
    cfg = SimpleNamespace(tushare=SimpleNamespace(exchange="SSE"))
    captured: list[tuple[str, object]] = []

    def _days(_start, _end, *, exchange, cfg, calendar_cache):
        captured.append((exchange, calendar_cache))
        return [pd.Timestamp("2024-01-02")]

    monkeypatch.setattr(inputs, "get_trade_days_cached", _days)
    marker = object()
    assert inputs.get_trade_days(
        "20240101", "20240102", cfg=cfg, calendar_cache=marker
    ) == [pd.Timestamp("2024-01-02")]
    assert captured == [("SSE", marker)]
    assert inputs.get_trade_days("20240101", "20240102", exchange="SZSE", cfg=cfg)
    assert captured[-1][0] == "SZSE"
    monkeypatch.setattr(inputs, "get_trade_days_cached", lambda *_args, **_kwargs: [])
    with pytest.raises(DataValidationError, match="trade_cal 为空"):
        inputs.get_trade_days("20240101", "20240102", cfg=cfg)


def test_signal_inputs_exposes_only_the_panel_native_calendar_boundary() -> None:
    assert inputs.__all__ == ["get_trade_days"]
    assert not hasattr(inputs, "read_and_concat_signal_files")
    assert not hasattr(inputs, "read_and_concat_signal_dict")
