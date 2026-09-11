from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import backtest.fixed_rebalance_runner as fixed_runner
import data.market_data as market_data
import data.market_panel as market_panel
from backtest.fixed_rebalance_runner import (
    build_target_weight_decision,
    parse_fixed_rebalance_dates,
    parse_fixed_rebalance_weights,
)
from core.exceptions import DataValidationError
from tests_support.panel_native_fixtures import make_quote_store


pytestmark = pytest.mark.unit


def _price_frame(stock_code: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-02-01"]),
            "stock_code": [stock_code] * 3,
            "open": [10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "volume": [1_000_000] * 3,
        }
    )


def _cfg(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        portfolio=SimpleNamespace(initial_capital=10_000.0, lot_size=1, cash_buffer_pct=0.0),
        transaction_cost=SimpleNamespace(
            enable=False,
            commission_rate=0.0003,
            min_commission=0.0,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
            include_buy_commission=True,
            include_sell_commission=True,
        ),
        fixed_rebalance=SimpleNamespace(
            target_weights='{"AAA.SH": 0.5, "BBB.SH": 0.5}',
            symbol_type="etf",
            rebalance_frequency="month_start",
            rebalance_dates="",
            buy_price_col="open",
            sell_price_col="open",
            mark_price_col="close",
            normalize_weights=False,
        ),
    )


def test_parse_fixed_rebalance_weights_accepts_json_and_assignments(tmp_path: Path) -> None:
    assert parse_fixed_rebalance_weights('{"aaa.sh": 0.25, "BBB.SH": 0.75}') == {
        "AAA.SH": 0.25,
        "BBB.SH": 0.75,
    }
    assert parse_fixed_rebalance_weights("aaa.sh=0.4, bbb.sh:0.6") == {
        "AAA.SH": 0.4,
        "BBB.SH": 0.6,
    }

    weights_path = tmp_path / "weights.json"
    weights_path.write_text('{"CCC.SH": 1.0}', encoding="utf-8")
    assert parse_fixed_rebalance_weights("weights.json", base_dir=tmp_path) == {"CCC.SH": 1.0}


def test_parse_fixed_rebalance_dates_accepts_json_and_csv() -> None:
    assert parse_fixed_rebalance_dates('["2024-01-01", "2024-02-01"]') == (
        "2024-01-01",
        "2024-02-01",
    )
    assert parse_fixed_rebalance_dates("2024-01-01,2024-02-01") == (
        "2024-01-01",
        "2024-02-01",
    )


def test_build_target_weight_decision_routes_symbol_type_and_market_data(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def _fake_loader(codes, *, cfg, symbol_type, start_date, end_date):
        captured["codes"] = tuple(codes)
        captured["symbol_type"] = symbol_type
        captured["start_date"] = start_date
        captured["end_date"] = end_date
        return make_quote_store({code: _price_frame(code) for code in codes})

    monkeypatch.setattr(fixed_runner, "load_fixed_rebalance_quote_store", _fake_loader)
    official_trade_days = pd.DatetimeIndex(
        ["2024-01-02", "2024-01-03", "2024-01-04", "2024-02-01"]
    )

    decision = build_target_weight_decision(
        cfg=_cfg(tmp_path),
        start_time="20240101",
        end_time="20240201",
        trade_days=official_trade_days,
    )

    assert captured["codes"] == ("AAA.SH", "BBB.SH")
    assert captured["symbol_type"] == "etf"
    assert dict(decision.target_weights) == {"AAA.SH": 0.5, "BBB.SH": 0.5}
    assert decision.target_weight_plan is not None
    assert dict(decision.target_weight_plan.weights) == {
        "AAA.SH": 0.5,
        "BBB.SH": 0.5,
    }
    assert decision.symbol_type == "etf"
    assert decision.trade_days.equals(official_trade_days)
    assert decision.quote_store.trade_days.tolist() == pd.to_datetime(
        ["2024-01-02", "2024-01-03", "2024-02-01"]
    ).tolist()
    assert decision.quote_store.stock_codes == ("AAA.SH", "BBB.SH")


def test_build_target_weight_decision_requires_explicit_calendar_before_loading_quotes(
    monkeypatch,
    tmp_path: Path,
) -> None:
    def _unexpected_quote_load(*args, **kwargs):
        raise AssertionError("quote loading must not run without the official calendar")

    monkeypatch.setattr(fixed_runner, "load_fixed_rebalance_quote_store", _unexpected_quote_load)

    with pytest.raises(DataValidationError, match="fixed_rebalance.trade_days"):
        build_target_weight_decision(
            cfg=_cfg(tmp_path),
            start_time="20240101",
            end_time="20240201",
        )


def test_fixed_rebalance_stock_loader_honors_configured_panel(monkeypatch, tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    cfg.fixed_rebalance.symbol_type = "stock"
    cfg.panel = SimpleNamespace(source="parquet")
    expected = {code: _price_frame(code) for code in ("AAA.SH", "BBB.SH")}
    captured: dict[str, object] = {}

    monkeypatch.setattr(market_data, "_get_local_data_dir", lambda: None)
    monkeypatch.setattr(market_panel, "panel_source_from_env", lambda cfg: "parquet")

    def _fake_panel_loader(codes, **kwargs):
        captured["codes"] = tuple(codes)
        captured.update(kwargs)
        return expected

    monkeypatch.setattr(market_panel, "preload_panel_ohlcv_frames", _fake_panel_loader)

    quotes = fixed_runner.load_fixed_rebalance_quote_store(
        ["AAA.SH", "BBB.SH"],
        cfg=cfg,
        symbol_type="stock",
        start_date="20240101",
        end_date="20240201",
    )

    assert quotes.stock_codes == ("AAA.SH", "BBB.SH")
    assert quotes.index.row_count == 6
    assert captured["codes"] == ("AAA.SH", "BBB.SH")
    assert captured["start_date"] == "20240101"
    assert captured["end_date"] == "20240201"
    assert captured["cfg"] is cfg
