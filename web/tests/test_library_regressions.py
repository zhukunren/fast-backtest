from __future__ import annotations

import json
import os
import sys
import threading
import time
import configparser
from types import SimpleNamespace
from pathlib import Path

import pandas as pd
import pytest
import data

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import web.library as library
import web.run_config as run_config
from web.server import app
from backtest.results import PortfolioArtifacts, PortfolioStageResult
from web.exporter import build_daily_holdings_payload, build_net_value_payload, build_trades_payload
from web.tools import rebuild_daily_holdings_cache as holdings_cache_tool
from web.tools import clean_invalid_library_cache as clean_cache_tool
from web.tools import strip_legacy_library_metadata as strip_legacy_meta_tool
from web.tools import check_strategy_library_health as health_tool


def _snapshot_progress() -> dict:
    return library.get_progress()


def test_sort_library_entries_treats_zero_return_as_real_value():
    entries = [
        {"name": "zero", "status": "completed", "cum_return": 0.0, "family": "builtin"},
        {"name": "neg", "status": "completed", "cum_return": -0.1, "family": "builtin"},
        {"name": "pos", "status": "completed", "cum_return": 0.2, "family": "builtin"},
    ]

    sorted_entries = library._sort_library_entries(entries)

    assert [item["name"] for item in sorted_entries] == ["pos", "zero", "neg"]
    assert [item["rank"] for item in sorted_entries] == [1, 2, 3]


def test_export_daily_holdings_tolerates_missing_optional_columns(tmp_path):
    class Portfolio:
        pass

    class RuntimeBundle:
        pass

    runtime_bundle = RuntimeBundle()
    runtime_bundle.portfolio = Portfolio()
    runtime_bundle.portfolio.return_date_with_returns_dict = {
        "df_2_1_with_returns": pd.DataFrame({
            "trade_date": ["2024-01-03", "2024-01-02"],
            "stock_code": ["300002.SZ", "300001.SZ"],
            "direction": ["", "buy"],
            "net_value": [1.1, 1.0],
        })
    }

    library._export_daily_holdings(runtime_bundle, tmp_path)

    payload = json.loads((tmp_path / "daily_holdings.json").read_text(encoding="utf-8"))
    assert payload["dates"] == ["2024-01-02", "2024-01-03"]
    assert payload["holdings_by_date"]["2024-01-02"] == [{
        "slot": "2-1",
        "code": "300001.SZ",
        "name": "",
        "dir": "buy",
        "close": None,
        "shares": None,
        "original_shares": None,
        "shares_scaled": False,
        "holding_value": None,
        "cost_price": None,
        "cost_value": None,
        "unrealized_pnl": None,
        "unrealized_pnl_pct": None,
        "nv": 1.0,
        "utilization_rate": None,
        "effective_position_ratio": None,
    }]
    assert payload["summary_by_date"]["2024-01-02"] == {
        "net_value": 1.0,
        "asset": None,
        "cash": None,
        "position_value": None,
        "cum_pnl": None,
        "daily_pnl": None,
        "realized_pnl": None,
        "unrealized_pnl": None,
        "daily_return": None,
        "holding_count": 1,
    }


def test_build_daily_holdings_payload_keeps_slot_like_summary_asset_consistent_with_net_value():
    slot_a_nv = 1.1842735149480887
    slot_b_nv = 1.1530630616988002
    portfolio_nv = (slot_a_nv + slot_b_nv) / 2.0
    raw_asset_sum = round(302991.0635828001 + 288265.76542470005, 2)
    expected_asset = round(500000.0 * portfolio_nv, 2)
    expected_position_value = 272916.0
    expected_cash = round(expected_asset - expected_position_value, 2)

    slot_a = pd.DataFrame({
        "trade_date": ["2024-01-02", "2024-01-03"],
        "stock_code": ["", ""],
        "close": [0.0, 0.0],
        "shares": [0, 0],
        "equity": [250000.0, 302991.0635828001],
        "cash": [250000.0, 302991.0635828001],
        "position_value_abs": [0.0, 0.0],
        "net_value": [1.0, slot_a_nv],
        "utilization_rate": [0.0, 0.0],
        "effective_position_ratio": [0.0, 0.0],
    })
    slot_b = pd.DataFrame({
        "trade_date": ["2024-01-02", "2024-01-03"],
        "stock_code": ["", "301118.SZ"],
        "close": [0.0, 20.52],
        "shares": [0, 13300],
        "equity": [250000.0, 288265.76542470005],
        "cash": [250000.0, 15349.765424700046],
        "position_value_abs": [0.0, expected_position_value],
        "net_value": [1.0, slot_b_nv],
        "utilization_rate": [0.0, 0.9467513410685956],
        "effective_position_ratio": [0.0, 0.9467513410685956],
    })
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame({
            "trade_date": ["2024-01-02", "2024-01-03"],
            "sum_net_value": [1.0, portfolio_nv],
            "daily_return": [0.0, portfolio_nv - 1.0],
        }),
        stage=PortfolioStageResult(
            return_date_with_returns_dict={
                "df_1_1_with_returns": slot_a,
                "df_1_2_with_returns": slot_b,
            }
        ),
    )

    payload = build_daily_holdings_payload(artifacts)

    assert payload is not None
    summary = payload["summary_by_date"]["2024-01-03"]
    assert summary["net_value"] == round(portfolio_nv, 4)
    assert summary["asset"] == expected_asset
    assert summary["position_value"] == expected_position_value
    assert summary["cash"] == expected_cash
    assert round(summary["cash"] + summary["position_value"], 2) == summary["asset"]
    assert summary["asset"] != raw_asset_sum


def test_build_daily_holdings_payload_ignores_slot_like_empty_placeholder_rows_and_uses_initial_asset_hint():
    slot_a = pd.DataFrame({
        "trade_date": ["2024-01-02", "2024-01-03", "2024-01-06", "2024-01-07"],
        "stock_code": [None, None, "300001.SZ", None],
        "close": [None, None, 11.0, None],
        "position": [0, 0, 1, 0],
        "net_value": [1.0, 1.0, 1.1, 1.1],
        "utilization_rate": [0.0, 0.0, 1.0, 1.0],
        "effective_position_ratio": [0.0, 0.0, 1.0, 1.0],
        "buy_price": [None, None, 10.0, None],
        "shares": [None, None, 50000, None],
    })
    slot_b = pd.DataFrame({
        "trade_date": ["2024-01-02", "2024-01-03", "2024-01-06", "2024-01-07"],
        "stock_code": [None, None, None, None],
        "close": [None, None, None, None],
        "position": [0, 0, 0, 0],
        "net_value": [1.0, 1.0, 1.0, 1.0],
        "utilization_rate": [0.0, 0.0, 0.0, 0.0],
        "effective_position_ratio": [0.0, 0.0, 0.0, 0.0],
        "buy_price": [None, None, None, None],
        "shares": [None, None, None, None],
    })
    fills_df = pd.DataFrame({
        "trade_date": ["2024-01-06", "2024-01-07"],
        "slot_id": ["df_1_1", "df_1_1"],
        "stock_code": ["300001.SZ", "300001.SZ"],
        "side": ["buy", "sell"],
        "qty": [50000, 50000],
        "price": [10.0, 11.0],
        "cash_delta": [-500000.0, 550000.0],
        "total_cost": [0.0, 0.0],
    })
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame({
            "trade_date": ["2024-01-02", "2024-01-03", "2024-01-06", "2024-01-07"],
            "sum_net_value": [1.0, 1.0, 1.05, 1.05],
            "daily_return": [0.0, 0.0, 0.05, 0.0],
        }),
        stage=PortfolioStageResult(
            return_date_with_returns_dict={
                "df_1_1_with_returns": slot_a,
                "df_1_2_with_returns": slot_b,
            },
            portfolio_fills_df=fills_df,
        ),
    )

    payload = build_daily_holdings_payload(artifacts, initial_asset_hint=1000000.0)

    assert payload is not None
    assert "2024-01-02" not in payload["holdings_by_date"]
    assert "2024-01-03" not in payload["holdings_by_date"]
    assert payload["holdings_by_date"]["2024-01-06"] == [{
        "slot": "1-1",
        "code": "300001.SZ",
        "name": "",
        "dir": "",
        "close": 11.0,
        "shares": 50000,
        "original_shares": 50000,
        "shares_scaled": False,
        "holding_value": 550000.0,
        "cost_price": 10.0,
        "cost_value": 500000.0,
        "unrealized_pnl": 50000.0,
        "unrealized_pnl_pct": 0.1,
        "nv": 1.1,
        "utilization_rate": 1.0,
        "effective_position_ratio": 1.0,
    }]
    summary_open = payload["summary_by_date"]["2024-01-06"]
    assert summary_open["asset"] == 1050000.0
    assert summary_open["position_value"] == 550000.0
    assert summary_open["cash"] == 500000.0
    assert summary_open["daily_pnl"] == 50000.0
    assert summary_open["unrealized_pnl"] == 50000.0
    assert summary_open["holding_count"] == 1
    summary_exit = payload["summary_by_date"]["2024-01-07"]
    assert summary_exit["asset"] == 1050000.0
    assert summary_exit["position_value"] == 0.0
    assert summary_exit["cash"] == 1050000.0
    assert summary_exit["daily_pnl"] == 0.0
    assert summary_exit["unrealized_pnl"] is None
    assert summary_exit["realized_pnl"] == 50000.0
    assert summary_exit["holding_count"] == 0


def test_build_daily_holdings_payload_broker_derives_per_position_effective_ratio():
    merged_df = pd.DataFrame({
        "trade_date": pd.to_datetime(["2024-01-03"]),
        "sum_net_value": [1.0],
        "daily_return": [0.0],
        "equity": [10000.0],
        "equity_raw": [10000.0],
        "cash": [5000.0],
        "position_value": [5000.0],
        "utilization_rate": [0.5],
        "utilization_rate_raw": [0.8],
        "effective_position_ratio": [0.5],
    })
    merged_df.attrs["daily_position_snapshots"] = [
        {
            "trade_date": "2024-01-03",
            "positions": [
                {"stock_code": "AAA.SZ", "qty": 100, "close": 30.0},
                {"stock_code": "BBB.SZ", "qty": 50, "close": 100.0},
            ],
        }
    ]

    payload = build_daily_holdings_payload(PortfolioArtifacts(merged_df=merged_df))

    assert payload is not None
    rows = sorted(payload["holdings_by_date"]["2024-01-03"], key=lambda item: item["code"])
    assert rows[0]["code"] == "AAA.SZ"
    assert rows[0]["holding_value"] == 1875.0
    assert rows[0]["effective_position_ratio"] == 0.1875
    assert rows[0]["utilization_rate"] == 0.3
    assert rows[0]["shares_scaled"] is True
    assert rows[1]["code"] == "BBB.SZ"
    assert rows[1]["holding_value"] == 3125.0
    assert rows[1]["effective_position_ratio"] == 0.3125
    assert rows[1]["utilization_rate"] == 0.5
    assert rows[1]["shares_scaled"] is True
    assert round(sum(float(row["effective_position_ratio"]) for row in rows), 4) == 0.5


def test_build_net_value_payload_sorts_dates_and_keeps_latest_duplicate():
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame({
            "trade_date": ["2024-01-03", "2024-01-02", "2024-01-03", "2024-01-04"],
            "sum_net_value": [1.3, 1.0, 1.2, 1.1],
            "utilization_rate": [0.3, 0.0, 0.2, 0.1],
        })
    )

    payload = build_net_value_payload(artifacts)

    assert payload is not None
    assert payload["dates"] == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert payload["net_value"] == [1.0, 1.2, 1.1]
    assert payload["drawdown"] == [0.0, 0.0, -0.083333]
    assert payload["utilization"] == [0.0, 0.2, 0.1]


def test_compute_derived_metrics_sorts_net_value_and_derives_calmar_without_drawdown(
    tmp_path,
    monkeypatch,
):
    library_root = tmp_path / "strategy_library"
    cache_dir = library_root / "demo_strategy" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "net_value.json").write_text(
        json.dumps(
            {
                "dates": ["2024-01-03", "2024-01-02", "2024-01-04"],
                "net_value": [1.2, 1.0, 1.1],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "_read_benchmark_daily", lambda *args, **kwargs: None)

    metrics = library.compute_derived_metrics("demo_strategy")

    daily_returns = [0.2, 1.1 / 1.2 - 1.0]
    mean_r = sum(daily_returns) / len(daily_returns)
    variance = sum((value - mean_r) ** 2 for value in daily_returns) / len(daily_returns)
    expected_sharpe = round((mean_r / (variance ** 0.5)) * (250 ** 0.5), 4)
    expected_ann_raw = (1.1 ** (250 / 2)) - 1.0
    assert metrics is not None
    assert metrics["ann_return"] == round(expected_ann_raw, 6)
    assert metrics["sharpe"] == expected_sharpe
    assert metrics["calmar"] == round(expected_ann_raw / 0.08333333333333337, 4)
    assert metrics["max_dd_days"] == 1


def test_compute_derived_metrics_zero_volatility_has_explicit_sharpe(
    tmp_path,
    monkeypatch,
):
    library_root = tmp_path / "strategy_library"
    cache_dir = library_root / "demo_strategy" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "net_value.json").write_text(
        json.dumps(
            {
                "dates": ["2024-01-02", "2024-01-03", "2024-01-04"],
                "net_value": [1.0, 1.0, 1.0],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "_read_benchmark_daily", lambda *args, **kwargs: None)

    metrics = library.compute_derived_metrics("demo_strategy")

    assert metrics is not None
    assert metrics["ann_return"] == 0.0
    assert metrics["sharpe"] == 0.0
    assert metrics["calmar"] is None


def test_rebuild_daily_holdings_cache_rewrites_payload_from_strategy_outputs(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    (strategy_dir / "cache").mkdir(parents=True, exist_ok=True)
    (strategy_dir / "return_date_with_returns").mkdir(parents=True, exist_ok=True)
    (strategy_dir / "net_value_unique_date").mkdir(parents=True, exist_ok=True)

    pd.DataFrame({
        "trade_date": ["2024-01-02", "2024-01-03"],
        "sum_net_value": [1.0, 1.1],
        "daily_return": [0.0, 0.1],
    }).to_csv(
        strategy_dir / "net_value_unique_date" / "merged_net_value_with_sum.csv",
        index=False,
        encoding="utf-8",
    )
    pd.DataFrame({
        "trade_date": ["2024-01-03"],
        "stock_code": ["300001.SZ"],
        "stock_name": ["示例股票"],
        "direction": ["buy"],
        "close": [10.0],
        "shares": [100],
        "position_value_abs": [1000.0],
        "equity": [1100.0],
        "net_value": [1.1],
        "utilization_rate": [0.9090909],
        "effective_position_ratio": [0.9090909],
    }).to_csv(
        strategy_dir / "return_date_with_returns" / "df_1_1_with_returns.csv",
        index=False,
        encoding="utf-8",
    )

    monkeypatch.setattr(holdings_cache_tool, "LIBRARY_ROOT", library_root)

    result = holdings_cache_tool.rebuild_strategy_daily_holdings("demo_strategy")

    payload = json.loads(result.output_path.read_text(encoding="utf-8"))
    summary = payload["summary_by_date"]["2024-01-03"]
    assert result.date_count == 2
    assert result.holding_row_count == 1
    assert payload["dates"] == ["2024-01-02", "2024-01-03"]
    assert summary["asset"] == round(summary["cash"] + summary["position_value"], 2)
    assert summary["holding_count"] == 1
    assert payload["holdings_by_date"]["2024-01-03"][0]["code"] == "300001.SZ"


def test_get_library_daily_holdings_rejects_legacy_payload_shape(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    cache_dir = library_root / "demo_strategy" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "daily_holdings.json").write_text(
        json.dumps(
            {
                "2024-01-02": [{"slot": "1-1", "code": "AAA.SZ", "dir": "buy", "close": 10.0, "nv": 1.0}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    assert library.get_library_daily_holdings("demo_strategy") is None


def test_get_library_daily_holdings_rejects_missing_dates_field(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    cache_dir = library_root / "demo_strategy" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "daily_holdings.json").write_text(
        json.dumps(
            {
                "holdings_by_date": {
                    "2024-01-02": [{"slot": "1-1", "code": "AAA.SZ"}],
                },
                "summary_by_date": {
                    "2024-01-02": {"holding_count": 1},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    assert library.get_library_daily_holdings("demo_strategy") is None


def test_get_library_net_value_adds_benchmark_and_excess_curves_with_sz_fallback(
    tmp_path,
    monkeypatch,
):
    library_root = tmp_path / "strategy_library"
    cache_dir = library_root / "demo_strategy" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "net_value.json").write_text(
        json.dumps({
            "dates": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "net_value": [1.0, 1.1, 1.21],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    calls: list[str] = []

    def fake_read_benchmark_daily(symbol_code: str, trade_dates: list[str], *, start_date: str, end_date: str):
        calls.append(symbol_code)
        assert trade_dates == ["2024-01-02", "2024-01-03", "2024-01-04"]
        assert start_date == "20240102"
        assert end_date == "20240104"
        if symbol_code != "399006.SZ":
            raise FileNotFoundError(f"missing {symbol_code} table")
        return pd.DataFrame({
            "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "close": [100.0, 105.0, 110.0],
        })

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "_read_benchmark_daily", fake_read_benchmark_daily)

    payload = library.get_library_net_value("demo_strategy")

    assert payload is not None
    assert calls == ["399006.SZ"]
    assert payload["benchmark_code"] == "399006.SZ"
    assert payload["benchmark_source_code"] == "399006.SZ"
    assert payload["benchmark_label"] == "创业板指 399006.SZ"
    assert payload["benchmark_net_value"] == [1.0, 1.05, 1.1]
    assert payload["excess_net_value"] == [1.0, 1.047619, 1.1]


def test_get_library_net_value_adds_index_timing_regions(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "config.ini").write_text(
        "\n".join([
            "[strategy]",
            "module = strategy.py",
            "",
            "[backtest]",
            "start_time = 20240101",
            "end_time = 20240105",
            "offset_days = 250",
        ]),
        encoding="utf-8",
    )
    (strategy_dir / "strategy.py").write_text(
        "\n".join([
            "import pandas as pd",
            "STRATEGY_META = {'use_index_timing': True}",
            "def build_time_ok(stock_code):",
            "    return pd.DataFrame({",
            "        'trade_date': ['2023-12-29', '2024-01-02', '2024-01-03', '2024-01-04', '2024-01-05'],",
            "        'time_ok': [True, True, False, False, True],",
            "    })",
        ]),
        encoding="utf-8",
    )
    (cache_dir / "meta.json").write_text(
        json.dumps(
            {
                "strategy_module": "strategy.py",
                "strategy_meta": {"use_index_timing": True},
                "extra": {"status": "completed"},
                "cache_config": {
                    "schema": 2,
                    "static": {
                        "module": "strategy.py",
                        "backtest": {
                            "offset_days": 250,
                            "universe_prefixes": [],
                            "exclude_bj": False,
                            "exclude_st": False,
                        },
                        "run": {
                            "fast_pipeline": True,
                            "compute_metrics": False,
                            "build_topn_trade_segments_report": False,
                            "exec_buy_timing": "",
                            "exec_sell_timing": "",
                            "exec_shift_t1": False,
                        },
                        "portfolio": {"engine": "", "initial_capital": ""},
                        "transaction_cost": {"enable": False},
                    },
                    "source": library._source_file_signature(strategy_dir, strategy_dir / "strategy.py"),
                    "configured_window": {"start_time": "20240101", "end_time": "20240105"},
                    "date_source": "config",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cache_dir / "net_value.json").write_text(
        json.dumps(
            {
                "dates": ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"],
                "net_value": [1.0, 1.1, 1.05, 1.2],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "_build_benchmark_curves", lambda payload: {})

    default_payload = library.get_library_net_value("demo_strategy")
    assert default_payload is not None
    assert "timing" not in default_payload

    payload = library.get_library_net_value("demo_strategy", include_timing=True)

    assert payload is not None
    timing = payload["timing"]
    assert timing["enabled"] is True
    assert timing["summary"] == {"ok_days": 2, "blocked_days": 2, "total_days": 4}
    assert timing["states"] == [
        {"date": "2024-01-02", "time_ok": True},
        {"date": "2024-01-03", "time_ok": False},
        {"date": "2024-01-04", "time_ok": False},
        {"date": "2024-01-05", "time_ok": True},
    ]
    assert timing["regions"] == [
        {"start": "2024-01-02", "end": "2024-01-02", "time_ok": True, "label": "允许开仓"},
        {"start": "2024-01-03", "end": "2024-01-04", "time_ok": False, "label": "禁止开仓"},
        {"start": "2024-01-05", "end": "2024-01-05", "time_ok": True, "label": "允许开仓"},
    ]


def test_mismatched_strategy_cache_is_ignored_for_catalog_and_api(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )
    (cache_dir / "meta.json").write_text(
        json.dumps(
            {
                "strategy_module": "strategy_library.builtin.old_strategy",
                "extra": {"status": "completed"},
                "result": {"cum_return": 9.99},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cache_dir / "net_value.json").write_text(
        json.dumps({"dates": ["2024-01-02"], "net_value": [9.99]}, ensure_ascii=False),
        encoding="utf-8",
    )
    (cache_dir / "trades.json").write_text(json.dumps({"records": [{"pnl": 1.0}]}), encoding="utf-8")
    (cache_dir / "daily_holdings.json").write_text(
        json.dumps(
            {
                "dates": ["2024-01-02"],
                "holdings_by_date": {"2024-01-02": []},
                "summary_by_date": {"2024-01-02": {"holding_count": 0}},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    catalog = library.get_library_catalog()
    entry = catalog["items"][0]
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["has_cache"] is False
    assert entry["status"] == "idle"
    assert entry["cum_return"] is None
    assert library.get_library_detail("demo_strategy") is None
    assert library.get_library_net_value("demo_strategy") is None
    assert library.get_library_trades("demo_strategy") is None
    assert library.get_library_daily_holdings("demo_strategy") is None


def test_cache_with_mismatched_backtest_window_is_ignored(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "config.ini").write_text(
        "\n".join([
            "[strategy]",
            "module = strategy.py",
            "",
            "[backtest]",
            "start_time = 20240101",
            "end_time = 20241231",
        ]),
        encoding="utf-8",
    )
    (cache_dir / "meta.json").write_text(
        json.dumps(
            {
                "strategy_module": "strategy.py",
                "backtest": {"start_time": "20210101", "end_time": "20231231"},
                "extra": {"status": "completed"},
                "result": {"cum_return": 1.23},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cache_dir / "net_value.json").write_text(
        json.dumps({"dates": ["2021-01-04"], "net_value": [2.23]}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    entry = library.get_library_catalog()["items"][0]
    assert entry["has_cache"] is False
    assert entry["cache_status"] == "invalid"
    assert "回测起始日不一致" in entry["cache_reason"]
    assert entry["cache_actual_start_time"] == "20210101"
    assert entry["cache_actual_end_time"] == "20231231"
    assert entry["status"] == "idle"
    assert entry["cum_return"] is None
    assert library.get_library_detail("demo_strategy") is None
    assert library.get_library_net_value("demo_strategy") is None


def test_payload_without_meta_is_ignored_when_config_declares_module(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )
    (cache_dir / "net_value.json").write_text(
        json.dumps({"dates": ["2024-01-02"], "net_value": [1.23]}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    assert library.get_library_catalog()["items"][0]["has_cache"] is False
    assert library.get_library_catalog()["items"][0]["cache_status"] == "invalid"
    assert library.get_library_net_value("demo_strategy") is None


def test_cache_invalidates_when_local_strategy_source_changes(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    source_path = strategy_dir / "strategy.py"
    source_path.write_text("STRATEGY_META = {'top_n': 1}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240131\n",
        encoding="utf-8",
    )
    strat_cfg = library._parse_strategy_config(strategy_dir / "config.ini")
    cache_config = library._build_cache_config_signature(
        strat_cfg,
        effective_window={"start_time": "20240101", "end_time": "20240131"},
        strategy_dir=strategy_dir,
        source_path=source_path,
    )
    (cache_dir / "meta.json").write_text(
        json.dumps(
            {
                "strategy_module": "strategy.py",
                "extra": {"status": "completed"},
                "strategy_meta": {"top_n": 1},
                "result": {"cum_return": 0.2},
                "cache_config": cache_config,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cache_dir / "net_value.json").write_text(
        json.dumps({"dates": ["2024-01-02"], "net_value": [1.2]}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    entry = library.get_library_catalog()["items"][0]
    assert entry["cache_status"] == "valid"
    assert entry["version_status"] == "verified"
    assert entry["has_cache"] is True
    assert entry["top_n"] == 1

    source_path.write_text("STRATEGY_META = {'top_n': 99}\n", encoding="utf-8")

    entry = library.get_library_catalog()["items"][0]
    assert entry["cache_status"] == "invalid"
    assert entry["version_status"] == "changed"
    assert entry["cache_reason"] == "策略源码不一致"
    assert entry["has_cache"] is False
    assert entry["top_n"] == 99
    assert library.get_library_net_value("demo_strategy") is None


def test_schema1_cache_without_source_fingerprint_is_invalid_for_local_strategy(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {'top_n': 3}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240131\n",
        encoding="utf-8",
    )
    strat_cfg = library._parse_strategy_config(strategy_dir / "config.ini")
    cache_config = library._build_cache_config_signature(
        strat_cfg,
        effective_window={"start_time": "20240101", "end_time": "20240131"},
        strategy_dir=strategy_dir,
        source_path=strategy_dir / "strategy.py",
    )
    cache_config["schema"] = 1
    cache_config.pop("source", None)
    (cache_dir / "meta.json").write_text(
        json.dumps(
            {
                "strategy_module": "strategy.py",
                "extra": {"status": "completed"},
                "strategy_meta": {"top_n": 1},
                "result": {"cum_return": 0.2},
                "cache_config": cache_config,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    entry = library.get_library_catalog()["items"][0]
    assert entry["cache_status"] == "invalid"
    assert entry["cache_reason"] == "缓存缺少源码指纹"
    assert entry["has_cache"] is False
    assert entry["top_n"] == 3


def test_clean_invalid_library_cache_dry_run_and_apply(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\n",
        encoding="utf-8",
    )
    (cache_dir / "meta.json").write_text(
        json.dumps(
            {
                "strategy_module": "strategy.py",
                "backtest": {"start_time": "20210101"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(clean_cache_tool, "LIBRARY_ROOT", library_root)

    dry_run = clean_cache_tool.clean_invalid_library_caches(dry_run=True)
    assert [item.name for item in dry_run] == ["demo_strategy"]
    assert dry_run[0].removed is False
    assert cache_dir.is_dir()

    applied = clean_cache_tool.clean_invalid_library_caches(dry_run=False)
    assert [item.name for item in applied] == ["demo_strategy"]
    assert applied[0].removed is True
    assert not cache_dir.exists()


def test_strip_legacy_library_metadata_removes_only_deprecated_config_fields(tmp_path):
    library_root = tmp_path / "strategy_library"
    cache_dir = library_root / "demo_strategy" / "cache"
    run_meta_dir = library_root / "demo_strategy" / "run_meta"
    cache_dir.mkdir(parents=True, exist_ok=True)
    run_meta_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "strategy_module": "strategy.py",
        "config": {
            "run": {
                "engine": "v1",
                "v2_runner_mode": "batch",
                "v2_rule_module": "strategies.templates.v2_rule_template",
                "run_mode": "curve",
            },
            "ai": {"provider": "qwen"},
            "factors": {"output_dir": "out"},
            "backtest": {"start_time": "20240101"},
        },
        "result": {"final_net_value": 1.2},
    }
    meta_path = cache_dir / "meta.json"
    run_meta_path = run_meta_dir / "20240101.json"
    meta_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    run_meta_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    dry_run = strip_legacy_meta_tool.strip_legacy_library_metadata(root=library_root, dry_run=True)
    assert {item.path.name for item in dry_run} == {"meta.json", "20240101.json"}
    assert "v2_rule_module" in meta_path.read_text(encoding="utf-8")

    applied = strip_legacy_meta_tool.strip_legacy_library_metadata(root=library_root, dry_run=False)
    assert len(applied) == 2
    cleaned = json.loads(meta_path.read_text(encoding="utf-8"))
    assert cleaned["config"]["run"] == {"run_mode": "curve"}
    assert cleaned["config"]["backtest"] == {"start_time": "20240101"}
    assert cleaned["result"] == {"final_net_value": 1.2}
    assert "ai" not in cleaned["config"]
    assert "factors" not in cleaned["config"]


def test_strategy_library_health_reports_invalid_cache_warning(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\n",
        encoding="utf-8",
    )
    (cache_dir / "meta.json").write_text(
        json.dumps(
            {
                "strategy_module": "strategy.py",
                "backtest": {"start_time": "20210101"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(health_tool, "LIBRARY_ROOT", library_root)

    entries = health_tool.check_strategy_library_health()

    assert len(entries) == 1
    assert entries[0].status == "warning"
    assert entries[0].cache_status == "invalid"
    assert entries[0].issues == ["invalid_cache"]


def test_catalog_and_health_survive_malformed_config(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    ok_dir = library_root / "ok_strategy"
    ok_dir.mkdir(parents=True, exist_ok=True)
    (ok_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (ok_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    bad_dir = library_root / "bad_strategy"
    bad_dir.mkdir(parents=True, exist_ok=True)
    (bad_dir / "config.ini").write_text("[strategy\nmodule = strategy.py\n", encoding="utf-8")

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    catalog = library.get_library_catalog()
    assert {item["name"] for item in catalog["items"]} == {"bad_strategy", "ok_strategy"}

    health = library.get_library_health()
    bad_item = next(item for item in health["items"] if item["name"] == "bad_strategy")
    assert bad_item["status"] == "error"
    assert "invalid_config" in bad_item["issues"]
    assert health["overview"]["error"] == 1


def test_library_strategy_export_health_and_report_api(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    library_root = project_root / "web" / "strategy_library"
    strategy_dir = library_root / "demo_strategy"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {'top_n': 3}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "\n".join([
            "# 策略: Demo Strategy",
            "#",
            "# 说明: 用于研究分析接口测试",
            "",
            "[strategy]",
            "module = strategy.py",
            "",
            "[backtest]",
            "start_time = 20240101",
            "end_time = 20240108",
            "offset_days = 120",
            "universe_prefixes = 300,301",
            "exclude_bj = 1",
            "exclude_st = 1",
        ]),
        encoding="utf-8",
    )
    (cache_dir / "meta.json").write_text(
        json.dumps(
            {
                "strategy_module": "strategy.py",
                "timestamp": "2026-04-25T10:00:00",
                "backtest": {
                    "start_time": "20240101",
                    "end_time": "20240108",
                    "offset_days": 120,
                    "universe_prefixes": ["300", "301"],
                    "exclude_bj": True,
                    "exclude_st": True,
                },
                "extra": {"status": "completed"},
                "result": {
                    "cum_return": 0.08,
                    "max_drawdown": 0.02,
                    "final_net_value": 1.08,
                    "actual_segment_trade_count": 4,
                    "actual_segment_win_rate": 0.75,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cache_dir / "net_value.json").write_text(
        json.dumps(
            {
                "dates": [
                    "2024-01-02",
                    "2024-01-03",
                    "2024-01-04",
                    "2024-01-05",
                    "2024-01-08",
                ],
                "net_value": [1.0, 1.02, 1.01, 1.05, 1.08],
                "drawdown": [0.0, 0.0, -0.009804, 0.0, 0.0],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cache_dir / "trades.json").write_text(
        json.dumps(
            {
                "records": [
                    {"code": "300001.SZ", "pnl": 0.03},
                    {"code": "300002.SZ", "pnl": -0.01},
                    {"code": "300003.SZ", "pnl": 0.02},
                    {"code": "300004.SZ", "pnl": 0.01},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cache_dir / "daily_holdings.json").write_text(
        json.dumps(
            {
                "dates": ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"],
                "holdings_by_date": {"2024-01-02": []},
                "summary_by_date": {"2024-01-02": {"holding_count": 0}},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "_project_root", project_root)
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "_read_benchmark_daily", lambda *args, **kwargs: None)

    analysis = library.compute_library_strategy_analysis("demo_strategy")
    assert analysis is not None
    assert analysis["return_profile"]["cum_return"] == 0.08
    assert analysis["trade_profile"]["win_rate"] == 0.75
    assert analysis["period_stats"]["yearly"][0]["period"] == "2024"

    health = library.get_library_health()
    assert health["overview"]["ok"] == 1
    assert health["overview"]["valid_cache"] == 1

    csv_text = library.build_library_catalog_csv()
    assert csv_text.startswith("\ufeffname,title,status")
    assert "strategy_version" in csv_text.splitlines()[0]
    assert "demo_strategy" in csv_text

    report = library.build_strategy_markdown_report("demo_strategy")
    assert report is not None
    assert "# Demo Strategy" in report
    assert "## 研究诊断" in report

    with app.test_client() as client:
        health_response = client.get("/api/library/health")
        assert health_response.status_code == 200
        assert health_response.get_json()["overview"]["valid_cache"] == 1

        analysis_response = client.get("/api/library/demo_strategy/analysis")
        assert analysis_response.status_code == 200
        assert analysis_response.get_json()["name"] == "demo_strategy"

        export_response = client.get("/api/library/export?format=csv")
        assert export_response.status_code == 200
        assert "demo_strategy" in export_response.get_data(as_text=True)

        report_response = client.get("/api/library/demo_strategy/report?format=json")
        assert report_response.status_code == 200
        assert "## 研究诊断" in report_response.get_json()["content"]


def test_market_state_score_review_and_enhanced_compare_api(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"

    def write_strategy(name: str, net_values: list[float]) -> None:
        strategy_dir = library_root / name
        cache_dir = strategy_dir / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        (strategy_dir / "strategy.py").write_text("STRATEGY_META = {'top_n': 2}\n", encoding="utf-8")
        (strategy_dir / "config.ini").write_text(
            "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20240101\nend_time = 20240108\n",
            encoding="utf-8",
        )
        (cache_dir / "meta.json").write_text(
            json.dumps(
                {
                    "strategy_module": "strategy.py",
                    "backtest": {"start_time": "20240101", "end_time": "20240108"},
                    "extra": {"status": "completed"},
                    "result": {"cum_return": net_values[-1] / net_values[0] - 1.0},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        dates = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
        (cache_dir / "net_value.json").write_text(
            json.dumps(
                {
                    "dates": dates,
                    "net_value": net_values,
                    "benchmark_net_value": [1.0, 1.04, 1.02, 1.08, 1.01],
                    "benchmark_label": "Demo Benchmark",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (cache_dir / "trades.json").write_text(
            json.dumps(
                {
                    "records": [
                        {"trade_date": "2024-01-03", "stock_code": "AAA.SZ", "pnl": 0.04, "side": "sell"},
                        {"trade_date": "2024-01-05", "stock_code": "BBB.SZ", "pnl": -0.02, "side": "sell"},
                    ],
                    "execution_records": [
                        {"日期": "2024-01-03", "股票代码": "AAA.SZ", "方向": "卖出", "来源": "策略"},
                        {"日期": "2024-01-05", "股票代码": "BBB.SZ", "方向": "卖出", "来源": "风控"},
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (cache_dir / "daily_holdings.json").write_text(
            json.dumps(
                {
                    "dates": dates,
                    "holdings_by_date": {
                        "2024-01-03": [
                            {
                                "code": "AAA.SZ",
                                "name": "Alpha",
                                "holding_value": 2000.0,
                                "unrealized_pnl": 120.0,
                                "effective_position_ratio": 0.2,
                            }
                        ],
                        "2024-01-05": [
                            {
                                "code": "BBB.SZ",
                                "name": "Beta",
                                "holding_value": 1500.0,
                                "unrealized_pnl": -80.0,
                                "effective_position_ratio": 0.15,
                            }
                        ],
                    },
                    "summary_by_date": {
                        "2024-01-03": {"asset": 10000.0, "position_value": 2000.0},
                        "2024-01-05": {"asset": 10000.0, "position_value": 1500.0},
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (cache_dir / "position_changes.json").write_text(
            json.dumps([{"trade_date": "2024-01-05", "reason": "risk"}], ensure_ascii=False),
            encoding="utf-8",
        )

    write_strategy("demo_a", [1.0, 1.03, 1.01, 1.06, 1.04])
    write_strategy("demo_b", [1.0, 0.99, 1.0, 1.01, 1.02])
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "_read_benchmark_daily", lambda *args, **kwargs: None)

    market_state = library.compute_library_market_state_analysis("demo_a")
    assert market_state is not None
    assert market_state["states"]["trend"]
    analysis = library.compute_library_strategy_analysis("demo_a")
    assert analysis is not None
    assert analysis["score"]["components"]["regime_robustness"] >= 0
    assert analysis["market_state"]["benchmark_label"] == "Demo Benchmark"
    review = library.compute_library_holding_trade_review("demo_a")
    assert review is not None
    assert review["overview"]["unique_stock_count"] == 2
    assert review["overview"]["risk_event_count"] == 1
    compare = library.compute_enhanced_compare(["demo_a", "demo_b"])
    assert compare is not None
    assert compare["correlation_matrix"]["names"] == ["demo_a", "demo_b"]
    assert len(compare["rankings"]) == 2

    with app.test_client() as client:
        response = client.get("/api/library/demo_a/review")
        assert response.status_code == 200
        payload = response.get_json()
        assert payload["overview"]["unique_stock_count"] == 2

        compare_response = client.get("/api/compare/enhanced?names=demo_a,demo_b")
        assert compare_response.status_code == 200
        compare_payload = compare_response.get_json()
        assert compare_payload["correlation_matrix"]["names"] == ["demo_a", "demo_b"]
        assert len(compare_payload["rankings"]) == 2


def test_set_env_from_config_restores_original_value_when_overridden_twice(monkeypatch):
    monkeypatch.setenv("FAST_PIPELINE", "orig")

    saved: dict[str, str | None] = {}
    library._save_env_override(saved, "FAST_PIPELINE", "1")
    library._set_env_from_config({"run.fast_pipeline": "0"}, saved=saved)
    library._restore_env(saved)

    assert os.environ["FAST_PIPELINE"] == "orig"


def test_apply_web_run_env_defaults_disables_plot_window(monkeypatch):
    monkeypatch.setenv("RUN_QUIET", "outer-quiet")
    monkeypatch.setenv("FAST_PIPELINE", "outer-fast")
    monkeypatch.setenv("PLOT_NET_VALUE", "1")

    saved: dict[str, str | None] = {}
    library._apply_web_run_env_defaults(saved, {})

    assert os.environ["RUN_QUIET"] == "1"
    assert os.environ["FAST_PIPELINE"] == "1"
    assert os.environ["PLOT_NET_VALUE"] == "0"

    library._restore_env(saved)

    assert os.environ["RUN_QUIET"] == "outer-quiet"
    assert os.environ["FAST_PIPELINE"] == "outer-fast"
    assert os.environ["PLOT_NET_VALUE"] == "1"


def test_resolve_latest_backtest_end_time_clips_to_latest_stock_data(monkeypatch):
    monkeypatch.setattr(library, "_today_yyyymmdd", lambda: "20260319")
    monkeypatch.setattr(library, "_latest_trade_calendar_day", lambda start_date, end_date: "20260319")
    monkeypatch.setattr(library, "_probe_latest_stock_data_date", lambda start_date, end_date: "20260318")
    monkeypatch.setattr(library, "_latest_cached_strategy_date", lambda start_date, end_date: "20251231")

    end_time = library._resolve_latest_backtest_end_time("20240101")

    assert end_time == "20260318"


def test_resolve_latest_backtest_end_time_falls_back_to_cached_strategy_date(monkeypatch):
    monkeypatch.setattr(library, "_today_yyyymmdd", lambda: "20260319")
    monkeypatch.setattr(library, "_latest_trade_calendar_day", lambda start_date, end_date: "20260319")
    monkeypatch.setattr(library, "_probe_latest_stock_data_date", lambda start_date, end_date: "")
    monkeypatch.setattr(library, "_latest_cached_strategy_date", lambda start_date, end_date: "20251231")

    end_time = library._resolve_latest_backtest_end_time("20240101")

    assert end_time == "20251231"


def test_apply_web_backtest_window_overrides_start_and_end_time(monkeypatch):
    monkeypatch.setenv("START_TIME", "20230101")
    monkeypatch.setenv("TRADE_CAL_START", "20230101")
    monkeypatch.setenv("END_TIME", "20251231")
    monkeypatch.setenv("TRADE_CAL_END", "20251231")

    saved: dict[str, str | None] = {}
    library._set_env_from_config({"backtest.end_time": "20251231"}, saved=saved)
    effective_start, effective_end = library._apply_web_backtest_window(
        saved,
        {"backtest.start_time": "20240101"},
    )

    assert effective_start == "20240101"
    assert effective_end == "20261231"
    assert os.environ["START_TIME"] == "20240101"
    assert os.environ["TRADE_CAL_START"] == "20240101"
    assert os.environ["END_TIME"] == "20261231"
    assert os.environ["TRADE_CAL_END"] == "20261231"

    library._restore_env(saved)
    assert os.environ["START_TIME"] == "20230101"
    assert os.environ["TRADE_CAL_START"] == "20230101"
    assert os.environ["END_TIME"] == "20251231"
    assert os.environ["TRADE_CAL_END"] == "20251231"


def test_latest_cached_strategy_date_scans_net_value_dates(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    for name, last_date in (
        ("older", "2025-12-31"),
        ("latest", "2026-03-18"),
    ):
        cache_dir = library_root / name / "cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "net_value.json").write_text(
            json.dumps({
                "dates": ["2024-01-02", last_date],
                "net_value": [1.0, 1.1],
            }, ensure_ascii=False),
            encoding="utf-8",
        )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)

    assert library._latest_cached_strategy_date("20240101", "20260319") == "20260318"


def test_resolve_module_file_rejects_path_traversal_and_private_parts(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    module_path = project_root / "strategy_library" / "builtin" / "demo.py"
    module_path.parent.mkdir(parents=True, exist_ok=True)
    module_path.write_text("STRATEGY_META = {}\n", encoding="utf-8")
    monkeypatch.setattr(library, "_project_root", project_root)

    assert library._resolve_module_file("strategy_library.builtin.demo") == module_path.resolve()
    assert library._resolve_module_file("strategy_library.builtin..../../config") is None
    assert library._resolve_module_file("strategy_library.builtin._demo") is None
    assert library._resolve_module_file("strategy_library/builtin/demo") is None


def test_get_progress_returns_isolated_snapshot():
    original_progress = _snapshot_progress()
    try:
        library._progress_state.replace(
            {
                "running": False,
                "total": 1,
                "completed": 0,
                "current": "demo",
                "results": [{"name": "demo", "detail": {"codes": ["AAA.SZ"]}}],
                "elapsed_sec": 0.0,
                "start_time": 123.0,
            }
        )

        snapshot = library.get_progress()

        live = library._progress_state.snapshot(deep=True)
        live["results"][0]["detail"]["codes"].append("BBB.SZ")
        live["results"].append({"name": "later"})
        library._progress_state.replace(live)

        assert snapshot["results"] == [{"name": "demo", "detail": {"codes": ["AAA.SZ"]}}]
    finally:
        library._progress_state.replace(original_progress)


def test_reset_progress_state_clears_library_progress():
    original_progress = _snapshot_progress()
    try:
        library._progress_state.replace(
            {
                "running": True,
                "total": 1,
                "completed": 1,
                "current": "demo",
                "results": [{"name": "demo"}],
                "elapsed_sec": 0.0,
                "start_time": 123.0,
            }
        )

        snapshot = library.reset_progress_state()
        snapshot["results"].append({"name": "mutated"})

        assert library.get_progress() == library._empty_progress()
        assert snapshot["running"] is False
        assert snapshot["results"] == [{"name": "mutated"}]
    finally:
        library._progress_state.replace(original_progress)


def test_write_json_atomic_replaces_target_and_cleans_temp_files(tmp_path):
    target = tmp_path / "meta.json"
    target.write_text("{\"stale\": true}", encoding="utf-8")

    library._write_json_atomic(target, {"fresh": True})

    assert json.loads(target.read_text(encoding="utf-8")) == {"fresh": True}
    assert [path.name for path in tmp_path.iterdir() if path.name.endswith(".tmp")] == []


def test_export_cache_writes_all_json_outputs_via_atomic_helper(tmp_path, monkeypatch):
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02"]),
                "sum_net_value": [1.0],
            }
        )
    )
    cache_dir = tmp_path / "cache"
    writes: list[str] = []

    def fake_write_json_atomic(path: Path, payload, *, default=None) -> None:
        writes.append(path.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, default=default), encoding="utf-8")

    monkeypatch.setattr(library, "_write_json_atomic", fake_write_json_atomic)
    monkeypatch.setattr(library, "build_net_value_payload", lambda artifacts_arg: {"dates": ["2024-01-02"], "net_value": [1.0]})
    monkeypatch.setattr(library, "build_trades_payload", lambda artifacts_arg: {"records": []})
    monkeypatch.setattr(
        library,
        "build_daily_holdings_payload",
        lambda artifacts_arg: {"dates": ["2024-01-02"], "holdings_by_date": {}, "summary_by_date": {}},
    )
    monkeypatch.setattr(library, "build_positions_payload", lambda artifacts_arg: [{"name": "slot"}])
    monkeypatch.setattr(library, "_collect_position_changes_payload", lambda artifacts_arg: [{"slot": "1-1"}])

    library._export_cache(artifacts, {"name": "demo"}, cache_dir)

    assert writes == [
        "meta.json",
        "net_value.json",
        "trades.json",
        "daily_holdings.json",
        "positions.json",
        "position_changes.json",
    ]


def test_start_library_backtest_rejects_concurrent_requests(monkeypatch):
    release = threading.Event()
    original_progress = _snapshot_progress()

    def fake_run_single(name: str, date_overrides=None) -> dict[str, object]:
        release.wait(timeout=2)
        return {"name": name, "status": "completed", "duration_sec": 0.0}

    monkeypatch.setattr(library, "_run_single", fake_run_single)
    monkeypatch.setattr(library, "list_library", lambda: [{"name": "demo"}])
    library.reset_progress_state()

    barrier = threading.Barrier(3)
    results: list[bool] = []

    def worker() -> None:
        barrier.wait()
        results.append(library.start_library_backtest(["demo"]))

    threads = [threading.Thread(target=worker) for _ in range(2)]

    try:
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join()

        assert sorted(results) == [False, True]
    finally:
        release.set()
        deadline = time.time() + 2
        while library.is_running() and time.time() < deadline:
            time.sleep(0.01)
        library._progress_state.replace(original_progress)


def test_backtest_run_rejects_non_string_strategy_names():
    original_progress = _snapshot_progress()
    library.reset_progress_state()
    try:
        with app.test_client() as client:
            response = client.post("/api/backtest/run", json={"names": [123]})
    finally:
        library._progress_state.replace(original_progress)

    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid name: 123"


def test_build_library_run_overrides_applies_explicit_date_overrides(tmp_path):
    overrides = run_config.build_library_run_overrides(
        {
            "strategy.module": "strategy_library.builtin.demo",
            "backtest.start_time": "20240101",
            "backtest.end_time": "20241231",
        },
        output_root=tmp_path,
        date_overrides={
            "start_time": "20240201",
            "end_time": "20240229",
        },
    )

    assert overrides["backtest.start_time"] == "20240201"
    assert overrides["backtest.end_time"] == "20240229"
    assert overrides["run.run_mode"] == "curve"


def test_build_library_run_overrides_preserves_library_data_source_keys(tmp_path):
    overrides = run_config.build_library_run_overrides(
        {
            "strategy.module": "strategy.py",
            "panel.source": "off",
            "mysql.daily_fields": "amount,net_mf_amount,pre_close,pct_chg",
            "mysql.password": "do-not-forward",
        },
        output_root=tmp_path,
    )

    assert overrides["panel.source"] == "off"
    assert overrides["mysql.daily_fields"] == "amount,net_mf_amount,pre_close,pct_chg"
    assert "mysql.password" not in overrides


def test_cache_static_signature_tracks_library_data_source_keys():
    signature = library._cache_static_signature(
        {
            "strategy.module": "strategy.py",
            "backtest.offset_days": "250",
            "backtest.universe_prefixes": "300,301,688",
            "backtest.exclude_bj": "1",
            "backtest.exclude_st": "1",
            "portfolio.engine": "legacy",
            "transaction_cost.enable": "1",
            "panel.source": "off",
            "mysql.daily_fields": "amount,net_mf_amount,pre_close,pct_chg",
        }
    )

    assert signature["panel"] == {"source": "off"}
    assert signature["mysql"] == {
        "daily_fields": ["amount", "net_mf_amount", "pre_close", "pct_chg"]
    }


def test_resolve_effective_backtest_window_clips_requested_end_time(monkeypatch):
    monkeypatch.setattr(library, "_resolve_latest_backtest_end_time", lambda start_time: "20240228")

    window = library._resolve_effective_backtest_window(
        {"backtest.start_time": "20240101", "backtest.end_time": "20241231"},
        date_overrides={"start_time": "20240201", "end_time": "20240315"},
    )

    assert window == {"start_time": "20240201", "end_time": "20240228"}


def test_build_trades_payload_includes_execution_and_risk_rows_for_broker():
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame({
            "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "sum_net_value": [1.0, 0.98, 1.01],
            "final_position_ratio": [1.0, 0.8, 1.0],
            "risk_state": ["normal", "warning", "normal"],
            "dd_state": ["normal", "warning", "normal"],
        }),
        stage=PortfolioStageResult(
            portfolio_fills_df=pd.DataFrame([
                {
                    "order_id": "O1",
                    "trade_date": "2024-01-02",
                    "stock_code": "300001.SZ",
                    "side": "buy",
                    "qty": 100,
                    "price": 10.12,
                    "commission": 5.0,
                    "stamp_tax": 0.0,
                    "slippage_cost": 0.32,
                    "total_cost": 5.32,
                    "cash_delta": -1017.32,
                    "note": "",
                },
                {
                    "order_id": "O2",
                    "trade_date": "2024-01-04",
                    "stock_code": "300001.SZ",
                    "side": "sell",
                    "qty": 100,
                    "price": 10.55,
                    "commission": 5.0,
                    "stamp_tax": 1.06,
                    "slippage_cost": 0.28,
                    "total_cost": 6.34,
                    "cash_delta": 1048.66,
                    "note": "止盈卖出",
                },
                {
                    "order_id": "risk_1",
                    "trade_date": "2024-01-03",
                    "stock_code": "300001.SZ",
                    "side": "sell",
                    "qty": 20,
                    "price": 9.8,
                    "commission": 5.0,
                    "stamp_tax": 0.196,
                    "slippage_cost": 0.04,
                    "total_cost": 5.196,
                    "cash_delta": 190.804,
                    "note": "回撤风控触发；风控调仓 组合仓位 1.0000 -> 0.8000；回撤风控 WARNING",
                    "source": "risk",
                    "before_ratio": 1.0,
                    "after_ratio": 0.8,
                    "risk_reason": "回撤风控触发",
                    "risk_state": "NORMAL",
                    "dd_state": "WARNING",
                },
            ]),
            trade_segments_df=pd.DataFrame({
                "股票代码": ["300001.SZ"],
                "买入日期": ["20240102"],
                "卖出日期": ["20240104"],
            }),
        ),
    )

    payload = build_trades_payload(artifacts)

    assert payload is not None
    assert payload["columns"] == ["股票代码", "买入日期", "卖出日期"]
    assert payload["execution_columns"][0] == "日期"
    assert "手续费+印花税" in payload["execution_columns"]
    assert "风控原因" in payload["execution_columns"]
    assert payload["execution_meta"] == {"count": 3, "fill_count": 2, "risk_count": 1}
    assert [row["方向"] for row in payload["execution_records"]] == ["卖出", "卖出", "买入"]
    assert payload["execution_records"][0]["股数"] == 100
    assert payload["execution_records"][0]["手续费"] == 5.0
    assert payload["execution_records"][0]["滑点"] == 0.28
    assert payload["execution_records"][1]["来源"] == "风控"
    assert payload["execution_records"][1]["原仓位"] == 1.0
    assert payload["execution_records"][1]["目标仓位"] == 0.8
    assert payload["execution_records"][1]["风控原因"] == "回撤风控触发"
    assert payload["execution_records"][1]["回撤风控"] == "WARNING"
    assert "组合仓位 1.0000 -> 0.8000" in payload["execution_records"][1]["备注"]


def test_build_trades_payload_falls_back_to_legacy_execution_rows():
    artifacts = PortfolioArtifacts(
        stage=PortfolioStageResult(
            return_date_with_returns_dict={
                "df_2_1_with_returns": pd.DataFrame({
                    "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
                    "stock_code": ["300001.SZ", "300001.SZ", "300001.SZ"],
                    "shares": [0, 100, 0],
                    "buy_price": [None, 10.0, None],
                    "sell_price": [None, None, 10.8],
                    "commission": [0.0, 5.0, 5.4],
                    "stamp_tax": [0.0, 0.0, 1.08],
                    "slippage_cost": [0.0, 0.2, 0.3],
                    "total_cost": [0.0, 5.2, 6.78],
                })
            },
        ),
    )

    payload = build_trades_payload(artifacts)

    assert payload is not None
    assert payload["execution_meta"] == {"count": 2, "fill_count": 2, "risk_count": 0}
    assert [row["方向"] for row in payload["execution_records"]] == ["卖出", "买入"]
    assert payload["execution_records"][0]["组合"] == "2-1"
    assert payload["execution_records"][0]["股数"] == 100
    assert payload["execution_records"][0]["成交价"] == 10.8
    assert payload["execution_records"][0]["手续费+印花税"] == 6.78
    assert payload["execution_records"][1]["股数"] == 100
    assert payload["execution_records"][1]["手续费"] == 5.0


def test_build_trades_payload_falls_back_to_legacy_execution_rows_without_shares():
    artifacts = PortfolioArtifacts(
        stage=PortfolioStageResult(
            return_date_with_returns_dict={
                "df_1_1_with_returns": pd.DataFrame({
                    "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
                    "stock_code": ["300001.SZ", "300001.SZ", "300001.SZ"],
                    "buy_price": [None, 10.0, None],
                    "sell_price": [None, None, 10.8],
                })
            },
        ),
    )

    payload = build_trades_payload(artifacts)

    assert payload is not None
    assert payload["execution_meta"] == {"count": 2, "fill_count": 2, "risk_count": 0}
    assert [row["方向"] for row in payload["execution_records"]] == ["卖出", "买入"]
    assert payload["execution_records"][0]["股数"] is None
    assert payload["execution_records"][0]["成交价"] == 10.8
    assert "legacy 路径未提供股数与费用明细" in payload["execution_records"][0]["备注"]


def test_build_trades_payload_uses_per_stock_risk_fills_when_present():
    fills_df = pd.DataFrame([
        {
            "order_id": "order_1",
            "trade_date": "2024-01-02",
            "stock_code": "300001.SZ",
            "side": "buy",
            "qty": 100,
            "price": 10.0,
            "commission": 5.0,
            "stamp_tax": 0.0,
            "slippage_cost": 0.2,
            "total_cost": 5.0,
            "cash_delta": -1005.0,
            "note": "",
            "source": "strategy",
        }
    ])
    fills_df.attrs["risk_fills_df"] = pd.DataFrame([
        {
            "order_id": "risk_1",
            "trade_date": "2024-01-03",
            "stock_code": "300001.SZ",
            "side": "sell",
            "qty": 20,
            "price": 9.8,
            "commission": 5.0,
            "stamp_tax": 0.196,
            "slippage_cost": 0.04,
            "total_cost": 5.196,
            "cash_delta": 190.804,
            "note": "回撤风控触发；风控调仓 组合仓位 1.0000 -> 0.8000",
            "source": "risk",
            "before_ratio": 1.0,
            "after_ratio": 0.8,
            "risk_reason": "回撤风控触发",
            "risk_state": "NORMAL",
            "dd_state": "WARNING",
        }
    ])

    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame({
            "trade_date": ["2024-01-02", "2024-01-03"],
            "sum_net_value": [1.0, 0.99],
            "final_position_ratio": [1.0, 0.8],
            "effective_position_ratio": [1.0, 0.8],
            "utilization_rate_raw": [1.0, 1.0],
            "risk_state": ["normal", "warning"],
            "dd_state": ["normal", "warning"],
        }),
        stage=PortfolioStageResult(portfolio_fills_df=fills_df),
    )

    payload = build_trades_payload(artifacts)

    assert payload is not None
    assert payload["execution_meta"] == {"count": 2, "fill_count": 1, "risk_count": 1}
    assert [row["来源"] for row in payload["execution_records"]] == ["风控", "策略"]
    assert payload["execution_records"][0]["股数"] == 20
    assert payload["execution_records"][0]["风控原因"] == "回撤风控触发"
    assert payload["execution_records"][0]["原仓位"] == 1.0
    assert payload["execution_records"][0]["目标仓位"] == 0.8
    assert "组合仓位 1.0000 -> 0.8000" in payload["execution_records"][0]["备注"]


def test_build_trades_payload_uses_slot_labels_for_broker_execution_rows():
    fills_df = pd.DataFrame([
        {
            "order_id": "order_1",
            "slot_id": "df_2_1",
            "trade_date": "2024-01-03",
            "stock_code": "300001.SZ",
            "side": "buy",
            "qty": 100,
            "price": 10.0,
            "commission": 5.0,
            "stamp_tax": 0.0,
            "slippage_cost": 0.2,
            "total_cost": 5.2,
            "cash_delta": -1005.2,
            "source": "strategy",
        }
    ])
    artifacts = PortfolioArtifacts(stage=PortfolioStageResult(portfolio_fills_df=fills_df))

    payload = build_trades_payload(artifacts)

    assert payload is not None
    assert payload["execution_records"][0]["组合"] == "2-1"


def test_build_trades_payload_sorts_broker_execution_rows_by_numeric_order_suffix():
    artifacts = PortfolioArtifacts(
        stage=PortfolioStageResult(
            portfolio_fills_df=pd.DataFrame([
                {
                    "order_id": "order_10",
                    "trade_date": "2024-01-03",
                    "stock_code": "300010.SZ",
                    "side": "buy",
                    "qty": 100,
                    "price": 10.0,
                    "note": "later",
                    "source": "strategy",
                },
                {
                    "order_id": "order_2",
                    "trade_date": "2024-01-03",
                    "stock_code": "300002.SZ",
                    "side": "buy",
                    "qty": 100,
                    "price": 9.5,
                    "note": "earlier",
                    "source": "strategy",
                },
            ]),
        ),
    )

    payload = build_trades_payload(artifacts)

    assert payload is not None
    assert [row["股票代码"] for row in payload["execution_records"]] == ["300002.SZ", "300010.SZ"]
    assert [row["备注"] for row in payload["execution_records"]] == ["earlier", "later"]


def test_build_trades_payload_exports_order_records_for_ledger_engines():
    artifacts = PortfolioArtifacts(
        stage=PortfolioStageResult(
            portfolio_orders_df=pd.DataFrame(
                [
                    {
                        "order_id": "order_3",
                        "slot_id": "df_2_1",
                        "trade_date": "2024-01-03",
                        "stock_code": "300003.SZ",
                        "side": "buy",
                        "qty": 100,
                        "filled_qty": 0,
                        "price": 10.0,
                        "status": "rejected",
                        "reason": "insufficient_cash",
                        "source": "strategy",
                        "exec_price_type": "open",
                        "note": "",
                    },
                    {
                        "order_id": "order_2",
                        "slot_id": "df_2_1",
                        "trade_date": "2024-01-03",
                        "stock_code": "300002.SZ",
                        "side": "buy",
                        "qty": 100,
                        "filled_qty": 0,
                        "price": 9.9,
                        "status": "skipped",
                        "reason": "limit_locked",
                        "source": "strategy",
                        "exec_price_type": "open",
                        "note": "",
                    },
                    {
                        "order_id": "order_1",
                        "slot_id": "df_2_1",
                        "trade_date": "2024-01-02",
                        "stock_code": "300001.SZ",
                        "side": "buy",
                        "qty": 100,
                        "filled_qty": 100,
                        "price": 9.8,
                        "status": "filled",
                        "reason": "",
                        "source": "strategy",
                        "exec_price_type": "open",
                        "note": "filled",
                    },
                ]
            ),
        ),
    )

    payload = build_trades_payload(artifacts)

    assert payload is not None
    assert payload["order_columns"][0] == "日期"
    assert payload["order_meta"] == {
        "count": 3,
        "filled_count": 1,
        "rejected_count": 1,
        "skipped_count": 1,
        "cancelled_count": 0,
        "risk_count": 0,
    }
    assert [row["状态"] for row in payload["order_records"]] == ["已拒绝", "已跳过", "已成交"]
    assert [row["组合"] for row in payload["order_records"]] == ["2-1", "2-1", "2-1"]
    assert payload["order_records"][0]["原因"] == "insufficient_cash"
    assert payload["order_records"][0]["成交股数"] == 0
    assert payload["order_records"][2]["成交股数"] == 100


def test_build_trades_payload_sorts_order_records_by_numeric_suffix_across_sources():
    orders_df = pd.DataFrame(
        [
            {
                "order_id": "order_10",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-03",
                "stock_code": "300010.SZ",
                "side": "buy",
                "qty": 100,
                "filled_qty": 100,
                "price": 10.0,
                "status": "filled",
                "reason": "",
                "source": "strategy",
                "exec_price_type": "open",
                "note": "later",
            },
            {
                "order_id": "order_2",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-03",
                "stock_code": "300002.SZ",
                "side": "buy",
                "qty": 100,
                "filled_qty": 100,
                "price": 9.5,
                "status": "filled",
                "reason": "",
                "source": "strategy",
                "exec_price_type": "open",
                "note": "earlier",
            },
        ]
    )
    orders_df.attrs["risk_orders_df"] = pd.DataFrame(
        [
            {
                "order_id": "risk_11",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-03",
                "stock_code": "300011.SZ",
                "side": "sell",
                "qty": 50,
                "filled_qty": 50,
                "price": 10.8,
                "status": "filled",
                "reason": "回撤风控触发",
                "source": "risk",
                "exec_price_type": "close",
                "note": "risk",
            }
        ]
    )
    artifacts = PortfolioArtifacts(stage=PortfolioStageResult(portfolio_orders_df=orders_df))

    payload = build_trades_payload(artifacts)

    assert payload is not None
    assert [row["订单号"] for row in payload["order_records"]] == ["risk_11", "order_10", "order_2"]
    assert [row["来源"] for row in payload["order_records"]] == ["风控", "策略", "策略"]
    assert [row["组合"] for row in payload["order_records"]] == ["1-1", "1-1", "1-1"]


def test_build_trades_payload_merges_risk_orders_into_order_records():
    orders_df = pd.DataFrame(
        [
            {
                "order_id": "order_1",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-02",
                "stock_code": "300001.SZ",
                "side": "buy",
                "qty": 100,
                "filled_qty": 100,
                "price": 10.0,
                "status": "filled",
                "reason": "",
                "source": "strategy",
                "exec_price_type": "open",
                "note": "",
            }
        ]
    )
    orders_df.attrs["risk_orders_df"] = pd.DataFrame(
        [
            {
                "order_id": "risk_1",
                "slot_id": "df_1_1",
                "trade_date": "2024-01-03",
                "stock_code": "300001.SZ",
                "side": "sell",
                "qty": 20,
                "filled_qty": 20,
                "price": 9.8,
                "status": "filled",
                "reason": "回撤风控触发",
                "source": "risk",
                "exec_price_type": "close",
                "note": "回撤风控触发；风控调仓 槽位仓位 1.0000 -> 0.8000",
            }
        ]
    )
    artifacts = PortfolioArtifacts(stage=PortfolioStageResult(portfolio_orders_df=orders_df))

    payload = build_trades_payload(artifacts)

    assert payload is not None
    assert payload["order_meta"] == {
        "count": 2,
        "filled_count": 2,
        "rejected_count": 0,
        "skipped_count": 0,
        "cancelled_count": 0,
        "risk_count": 1,
    }
    assert [row["来源"] for row in payload["order_records"]] == ["风控", "策略"]
    assert payload["order_records"][0]["订单号"] == "risk_1"
    assert payload["order_records"][0]["原因"] == "回撤风控触发"


def test_run_single_writes_result_metrics_into_cached_meta(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )

    captured: dict[str, object] = {}
    fake_artifacts = object()
    fake_result = SimpleNamespace(
        final_net_value=1.23,
        max_drawdown=0.12,
        actual_segment_trade_count=7,
        actual_segment_avg_trade_return=0.015,
        actual_segment_win_rate=0.571,
        duration_sec=8.5,
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "get_config", lambda reload=True: object())
    monkeypatch.setattr(library, "build_library_run_overrides", lambda strat_cfg, output_root, date_overrides=None: {})
    monkeypatch.setattr(
        library,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={"run_id": "demo_run", "extra": {"status": "running"}},
            run_result=fake_result,
            artifacts=fake_artifacts,
        ),
    )
    monkeypatch.setattr(
        library,
        "_export_cache",
        lambda artifacts, meta, cache_dir: captured.update({
            "artifacts": artifacts,
            "meta": meta,
            "cache_dir": cache_dir,
        }),
    )

    result = library._run_single("demo")

    assert result["status"] == "completed"
    assert captured["artifacts"] is fake_artifacts
    meta = captured["meta"]
    assert meta["extra"]["status"] == "completed"
    assert meta["result"]["final_net_value"] == 1.23
    assert round(meta["result"]["cum_return"], 6) == 0.23
    assert meta["result"]["max_drawdown"] == 0.12
    assert meta["result"]["actual_segment_trade_count"] == 7
    assert meta["result"]["actual_segment_avg_trade_return"] == 0.015
    assert meta["result"]["actual_segment_win_rate"] == 0.571


def test_run_single_persists_failure_status_and_hides_stale_outputs(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    cache_dir = strategy_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )
    (cache_dir / "net_value.json").write_text(
        json.dumps({"dates": ["2024-01-02"], "net_value": [1.23]}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "get_config", lambda reload=True: object())
    monkeypatch.setattr(library, "build_library_run_overrides", lambda strat_cfg, output_root, date_overrides=None: {})
    monkeypatch.setattr(
        library,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="failed",
            error="database unavailable",
            meta={"run_id": "demo_failed", "extra": {"status": "running"}},
            run_result=None,
            artifacts=None,
        ),
    )

    result = library._run_single("demo")

    assert result["status"] == "failed"
    assert result["error"] == "database unavailable"
    failure_meta = json.loads((cache_dir / "meta.json").read_text(encoding="utf-8"))
    assert failure_meta["strategy_module"] == "strategy.py"
    assert failure_meta["extra"]["status"] == "failed"
    assert failure_meta["extra"]["error"] == "database unavailable"
    entry = library.get_library_catalog()["items"][0]
    assert entry["status"] == "failed"
    assert entry["status_label"] == "回测失败"
    assert entry["error"] == "database unavailable"
    assert library.get_library_net_value("demo") is None


def test_export_cache_removes_stale_payload_files_when_new_run_has_no_payloads(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    for filename in (
        "net_value.json",
        "trades.json",
        "daily_holdings.json",
        "positions.json",
        "position_changes.json",
    ):
        (cache_dir / filename).write_text('{"stale": true}', encoding="utf-8")

    artifacts = PortfolioArtifacts.empty()

    monkeypatch.setattr(library, "build_net_value_payload", lambda artifacts_arg: None)
    monkeypatch.setattr(library, "build_trades_payload", lambda artifacts_arg: {})
    monkeypatch.setattr(library, "build_daily_holdings_payload", lambda artifacts_arg: None)
    monkeypatch.setattr(library, "build_positions_payload", lambda artifacts_arg: [])
    monkeypatch.setattr(library, "_collect_position_changes_payload", lambda artifacts_arg: [])

    library._export_cache(artifacts, {"strategy_module": "strategy_library.builtin.demo"}, cache_dir)

    assert (cache_dir / "meta.json").is_file()
    assert not (cache_dir / "net_value.json").exists()
    assert not (cache_dir / "trades.json").exists()
    assert not (cache_dir / "daily_holdings.json").exists()
    assert not (cache_dir / "positions.json").exists()
    assert not (cache_dir / "position_changes.json").exists()


def test_run_single_persists_library_outputs_when_artifacts_exist(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )

    cfg = SimpleNamespace(run=SimpleNamespace(fast_pipeline=True))
    fake_artifacts = PortfolioArtifacts.empty()
    captured: dict[str, object] = {}

    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "get_config", lambda reload=True: object())
    monkeypatch.setattr(library, "build_library_run_overrides", lambda strat_cfg, output_root, date_overrides=None: {})
    monkeypatch.setattr(
        library,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={"extra": {"status": "running"}},
            run_result=SimpleNamespace(
                final_net_value=1.0,
                max_drawdown=0.0,
                actual_segment_trade_count=0,
                actual_segment_avg_trade_return=0.0,
                actual_segment_win_rate=0.0,
                duration_sec=1.0,
            ),
            artifacts=fake_artifacts,
            outcome=SimpleNamespace(ctx=SimpleNamespace(cfg=cfg)),
        ),
    )
    monkeypatch.setattr(library, "_export_cache", lambda artifacts, meta, cache_dir: None)
    monkeypatch.setattr(
        library,
        "_persist_library_outputs",
        lambda artifacts, cfg_arg: captured.update({"artifacts": artifacts, "cfg": cfg_arg}),
    )

    result = library._run_single("demo")

    assert result["status"] == "completed"
    assert captured["artifacts"] is fake_artifacts
    assert captured["cfg"] is cfg


def test_persist_library_outputs_writes_broker_fill_files(tmp_path):
    fills_df = pd.DataFrame([
        {
            "order_id": "order_2",
            "trade_date": "2024-01-03",
            "stock_code": "AAA.SZ",
            "side": "buy",
            "qty": 100,
            "source": "strategy",
        }
    ])
    fills_df.attrs["risk_fills_df"] = pd.DataFrame([
        {
            "order_id": "risk_1",
            "trade_date": "2024-01-04",
            "stock_code": "AAA.SZ",
            "side": "sell",
            "qty": 20,
            "source": "risk",
        }
    ])
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        stage=PortfolioStageResult(
            merged_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
            portfolio_orders_df=pd.DataFrame(),
            portfolio_fills_df=fills_df,
        ),
    )
    cfg = SimpleNamespace(
        run=SimpleNamespace(fast_pipeline=True, topn_candidate_factor=1.0),
        portfolio=SimpleNamespace(engine="broker"),
        paths=SimpleNamespace(
            signal_data=tmp_path / "signal_data",
            return_date=tmp_path / "return_date",
            return_date_with_returns=tmp_path / "return_date_with_returns",
            net_value_unique_date=tmp_path / "net_value_unique_date",
        ),
    )

    library._persist_library_outputs(artifacts, cfg)

    fills_path = tmp_path / "net_value_unique_date" / "portfolio_fills.csv"
    assert fills_path.exists()
    out_df = pd.read_csv(fills_path)
    assert out_df["order_id"].tolist() == ["order_2", "risk_1"]
    assert out_df["source"].tolist() == ["strategy", "risk"]


def test_run_single_clips_end_time_before_building_run_overrides(tmp_path, monkeypatch):
    library_root = tmp_path / "strategy_library"
    strategy_dir = library_root / "demo"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    (strategy_dir / "strategy.py").write_text("STRATEGY_META = {}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text(
        "[strategy]\nmodule = strategy.py\n",
        encoding="utf-8",
    )

    captured: dict[str, object] = {}
    monkeypatch.setattr(library, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library, "get_config", lambda reload=True: object())
    monkeypatch.setattr(library, "_resolve_latest_backtest_end_time", lambda start_time: "20240228")
    monkeypatch.setattr(
        library,
        "build_library_run_overrides",
        lambda strat_cfg, output_root, date_overrides=None: captured.setdefault("date_overrides", date_overrides) or {},
    )
    monkeypatch.setattr(
        library,
        "execute_web_backtest",
        lambda **kwargs: SimpleNamespace(
            status="completed",
            error=None,
            meta={},
            run_result=None,
            artifacts=None,
        ),
    )

    result = library._run_single(
        "demo",
        date_overrides={"start_time": "20240201", "end_time": "20240315"},
    )

    assert result["status"] == "completed"
    assert captured["date_overrides"] == {"start_time": "20240201", "end_time": "20240228"}


def test_start_library_backtest_passes_per_strategy_date_overrides(monkeypatch):
    release = threading.Event()
    original_progress = _snapshot_progress()
    captured: list[tuple[str, object]] = []

    def fake_run_single(name: str, date_overrides=None) -> dict[str, object]:
        captured.append((name, date_overrides))
        release.wait(timeout=2)
        return {"name": name, "status": "completed", "duration_sec": 0.0}

    monkeypatch.setattr(library, "_run_single", fake_run_single)
    monkeypatch.setattr(library, "list_library", lambda: [{"name": "demo"}])
    library.reset_progress_state()

    try:
        started = library.start_library_backtest(
            ["demo"],
            date_overrides={"demo": {"start_time": "20240201", "end_time": "20240229"}},
        )
        assert started is True

        deadline = time.time() + 2
        while not captured and time.time() < deadline:
            time.sleep(0.01)

        assert captured == [("demo", {"start_time": "20240201", "end_time": "20240229"})]
    finally:
        release.set()
        deadline = time.time() + 2
        while library.is_running() and time.time() < deadline:
            time.sleep(0.01)
        library._progress_state.replace(original_progress)


def test_codex_focus_medium_frontier_ge2_is_registered_in_web_library():
    strategy_dir = library.LIBRARY_ROOT / "codex_focus_medium_frontier_ge2"
    cfg_path = strategy_dir / "config.ini"
    strategy_path = strategy_dir / "strategy.py"

    assert cfg_path.is_file()
    assert strategy_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "codex_focus_medium_frontier_ge2")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"


@pytest.mark.parametrize(
    ("name", "expected_end", "expected_title", "buy_logic_snippet"),
    [
        (
            "codex_2024_2026_qualified_reclaim_chase",
            "20260602",
            "双段追击修复",
            "突破追击",
        ),
        (
            "codex_2024_now_ret400_win55_2x2",
            "20261231",
            "广度脉冲区间扩张",
            "成长板块全市场上涨广度",
        ),
        (
            "codex_chase_dd_control_breakout",
            "20260506",
            "回撤受控追涨突破",
            "强趋势回撤修复",
        ),
        (
            "codex_chase_momentum_breakout",
            "20261231",
            "动量追涨突破",
            "创 20 日新高",
        ),
        (
            "codex_fresh_accel_chase_breakout",
            "20261231",
            "新高加速追涨",
            "20 日高点突破",
        ),
        (
            "codex_net_mf_amount_pulse",
            "20261231",
            "主力净流入脉冲",
            "净流入金额",
        ),
        (
            "codex_post_burst_quiet_reclaim",
            "20261231",
            "爆发后静默修复",
            "近期爆发 K",
        ),
    ],
)
def test_unique_generated_strategies_are_registered_in_web_library(
    name: str,
    expected_end: str,
    expected_title: str,
    buy_logic_snippet: str,
):
    strategy_dir = library.LIBRARY_ROOT / name
    cfg_path = strategy_dir / "config.ini"
    strategy_path = strategy_dir / "strategy.py"
    generated_path = ROOT / "strategy_library" / "generated" / f"{name}.py"

    assert cfg_path.is_file()
    assert strategy_path.is_file()
    assert generated_path.is_file()
    assert strategy_path.read_bytes() == generated_path.read_bytes()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "start_time") == "20240101"
    assert parser.get("backtest", "end_time") == expected_end

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == name)
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == expected_title
    assert buy_logic_snippet in entry["buy_logic"]


def test_codex_net_mf_amount_pulse_uses_mysql_amount_fields_in_web_library():
    name = "codex_net_mf_amount_pulse"
    strategy_dir = library.LIBRARY_ROOT / name
    cfg_path = strategy_dir / "config.ini"
    strategy_path = strategy_dir / "strategy.py"

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")

    assert parser.get("panel", "source") == "off"
    assert parser.get("mysql", "daily_fields") == "amount,net_mf_amount,pre_close,pct_chg"

    strategy_meta = library._extract_strategy_meta(strategy_path)
    assert strategy_meta["price_columns"] == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
        "pre_close",
        "pct_chg",
    ]


def test_duplicate_generated_strategy_wrapper_is_cleaned_from_library():
    duplicate_name = "codex_v1_dd25_win53_2026_boost"

    assert not (ROOT / "strategy_library" / "generated" / f"{duplicate_name}.py").exists()
    assert not (library.LIBRARY_ROOT / duplicate_name).exists()

    from strategy_library import generated

    assert duplicate_name not in generated.__all__
    catalog = library.get_library_catalog()
    assert duplicate_name not in {item["name"] for item in catalog["items"]}


def test_bulk_0215_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0215_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0215_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复"
    assert entry["style_label"] == "超跌修复型"
    assert "短周期 RSI 自低位上穿 32" in entry["buy_logic"]


def test_bulk_0212_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0212_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0212_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复-短持版"
    assert entry["style_label"] == "超跌修复型"
    assert "成交量不弱于近 14 日均量" in entry["buy_logic"]
    assert "持有满 4 天" in entry["sell_logic"]


def test_bulk_0312_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0312_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0312_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复-沪指突破择时"
    assert entry["style_label"] == "指数择时修复型"
    assert "上证指数突破近 28 日高点" in entry["buy_logic"]
    assert "持有满 4 天" in entry["sell_logic"]


def test_bulk_0315_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0315_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0315_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复-创业板择时"
    assert entry["style_label"] == "指数择时修复型"
    assert "创业板指数 7 日均线站上 52 日均线" in entry["buy_logic"]
    assert "持有满 7 天" in entry["sell_logic"]


def test_bulk_0316_rsi_reclaim_is_registered_as_generated_strategy():
    strategy_dir = library.LIBRARY_ROOT / "bulk_0316_rsi_reclaim"
    cfg_path = strategy_dir / "config.ini"

    assert cfg_path.is_file()

    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    parser.read(str(cfg_path), encoding="utf-8")
    assert parser.get("strategy", "module") == "strategy.py"
    assert parser.get("backtest", "end_time") == "20261231"
    assert parser.get("portfolio", "engine") == "legacy"

    catalog = library.get_library_catalog()
    entry = next(item for item in catalog["items"] if item["name"] == "bulk_0316_rsi_reclaim")
    assert entry["module"] == "strategy.py"
    assert entry["family"] == "library"
    assert entry["local_source_file"] == "strategy.py"
    assert entry["title"] == "RSI回踩修复-双持仓快切"
    assert entry["style_label"] == "超跌修复型"
    assert "3x2 组合分散持仓" in entry["buy_logic"]
    assert "持有满 3 天" in entry["sell_logic"]
