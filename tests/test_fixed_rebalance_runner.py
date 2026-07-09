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
from backtest.fixed_rebalance_runner import (
    build_fixed_rebalance_stage_result,
    parse_fixed_rebalance_dates,
    parse_fixed_rebalance_weights,
)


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


def test_build_fixed_rebalance_stage_result_routes_symbol_type_and_artifacts(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def _fake_loader(codes, *, cfg, symbol_type, start_date, end_date):
        captured["codes"] = tuple(codes)
        captured["symbol_type"] = symbol_type
        captured["start_date"] = start_date
        captured["end_date"] = end_date
        return {code: _price_frame(code) for code in codes}

    monkeypatch.setattr(fixed_runner, "load_fixed_rebalance_price_frames", _fake_loader)

    stage = build_fixed_rebalance_stage_result(
        cfg=_cfg(tmp_path),
        start_time="20240101",
        end_time="20240201",
    )

    assert captured["codes"] == ("AAA.SH", "BBB.SH")
    assert captured["symbol_type"] == "etf"
    assert not stage.merged_df.empty
    assert not stage.portfolio_orders_df.empty
    assert not stage.portfolio_fills_df.empty
    assert stage.diagnostics["target_count"] == 2
