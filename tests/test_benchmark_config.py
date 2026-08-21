from __future__ import annotations

import configparser
import sys
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.reporting.benchmark import (
    _read_benchmark_daily_from_tushare,
    build_benchmark_curves_from_net_value_payload,
)
from config.sections_runtime import build_backtest
from core.exceptions import DataSourceError


def test_build_backtest_parses_benchmark_config() -> None:
    parser = configparser.ConfigParser(interpolation=None)
    parser["backtest"] = {
        "benchmark_code": "000300.SH",
        "benchmark_name": "沪深300",
        "benchmark_source_codes": "000300.SH,399300.SZ",
    }

    cfg = build_backtest(parser)

    assert cfg.benchmark_code == "000300.SH"
    assert cfg.benchmark_name == "沪深300"
    assert cfg.benchmark_source_codes == ("000300.SH", "399300.SZ")


def test_benchmark_payload_uses_configured_label_and_source_codes(monkeypatch) -> None:
    calls: list[str] = []

    def _fake_read(symbol_code: str, trade_dates: list[str], *, start_date: str, end_date: str, cfg=None) -> pd.DataFrame:
        calls.append(symbol_code)
        if symbol_code != "399300.SZ":
            raise FileNotFoundError(symbol_code)
        return pd.DataFrame(
            {
                "trade_date": pd.to_datetime(trade_dates),
                "close": [100.0, 105.0, 110.0],
            }
        )

    monkeypatch.setattr("backtest.reporting.benchmark._read_benchmark_daily", _fake_read)
    monkeypatch.setattr(
        "backtest.reporting.benchmark._read_benchmark_daily_from_tushare",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("no tushare")),
    )
    cfg = SimpleNamespace(
        backtest=SimpleNamespace(
            benchmark_code="000300.SH",
            benchmark_name="沪深300",
            benchmark_source_codes=("000300.SH", "399300.SZ"),
        )
    )
    payload = {
        "dates": ["2024-01-02", "2024-01-03", "2024-01-04"],
        "net_value": [1.0, 1.1, 1.21],
    }

    out = build_benchmark_curves_from_net_value_payload(payload, cfg=cfg)

    assert calls == ["000300.SH", "399300.SZ"]
    assert out["benchmark_name"] == "沪深300"
    assert out["benchmark_code"] == "000300.SH"
    assert out["benchmark_label"] == "沪深300 000300.SH"
    assert out["benchmark_source_code"] == "399300.SZ"
    assert out["benchmark_net_value"] == [1.0, 1.05, 1.1]


def test_benchmark_tushare_fallback_prefers_environment_token(monkeypatch) -> None:
    seen_tokens: list[str] = []

    class _FakePro:
        def index_daily(self, **kwargs) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "ts_code": ["000300.SH"],
                    "trade_date": ["20240102"],
                    "close": [100.0],
                }
            )

    def _fake_pro_api(token=None):
        seen_tokens.append(token)
        return _FakePro()

    monkeypatch.setenv("TUSHARE_TOKEN", "stale-inherited-token")
    monkeypatch.setattr(
        "backtest.reporting.benchmark._read_benchmark_daily",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("no local")),
    )
    monkeypatch.setitem(
        sys.modules,
        "tushare.pro.data_pro",
        SimpleNamespace(pro_api=_fake_pro_api),
    )
    cfg = SimpleNamespace(
        backtest=SimpleNamespace(
            benchmark_code="000300.SH",
            benchmark_name="沪深300",
            benchmark_source_codes=("000300.SH",),
        )
    )

    out = build_benchmark_curves_from_net_value_payload(
        {"dates": ["2024-01-02"], "net_value": [1.0]},
        cfg=cfg,
        config_loader=lambda: SimpleNamespace(tushare=SimpleNamespace(token="loader-token")),
    )

    assert seen_tokens == ["stale-inherited-token"]
    assert out["benchmark_net_value"] == [1.0]


def test_benchmark_tushare_fallback_rejects_missing_token_before_sdk(monkeypatch) -> None:
    calls: list[object] = []
    monkeypatch.setitem(
        sys.modules,
        "tushare.pro.data_pro",
        SimpleNamespace(pro_api=lambda **kwargs: calls.append(kwargs)),
    )

    with pytest.raises(DataSourceError, match="tk.csv"):
        _read_benchmark_daily_from_tushare(
            "000300.SH",
            start_date="20240102",
            end_date="20240102",
            cfg=SimpleNamespace(
                tushare=SimpleNamespace(token=""),
            ),
        )

    assert calls == []
