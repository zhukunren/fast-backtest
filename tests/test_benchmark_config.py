from __future__ import annotations

import configparser
from types import SimpleNamespace

import pandas as pd

from backtest.benchmark import build_benchmark_curves_from_net_value_payload
from config.sections_runtime import build_backtest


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

    def _fake_read(symbol_code: str, trade_dates: list[str], *, start_date: str, end_date: str) -> pd.DataFrame:
        calls.append(symbol_code)
        if symbol_code != "399300.SZ":
            raise FileNotFoundError(symbol_code)
        return pd.DataFrame(
            {
                "trade_date": pd.to_datetime(trade_dates),
                "close": [100.0, 105.0, 110.0],
            }
        )

    monkeypatch.setattr("backtest.benchmark._read_benchmark_daily", _fake_read)
    monkeypatch.setattr(
        "backtest.benchmark._read_benchmark_daily_from_tushare",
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
