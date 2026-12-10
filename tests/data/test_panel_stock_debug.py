from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.reporting.panel_debug import project_panel_stock, write_panel_debug
from core.panel_native import ColumnStore, PricePanel
from strategies.cross_section import apply_cross_section
from web.domains.codex.requests.contract import normalize_request
from web.domains.codex.requests.result_projection import project_panel_debug


def test_stock_projection_keeps_full_cross_section_and_never_mutates_inputs(tmp_path):
    frame = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "000001.SZ", "600001.SH", "600001.SH"],
            "trade_date": pd.to_datetime(["2025-01-02", "2025-01-03"] * 2),
            "open": [10.0, 11.0, 20.0, 22.0],
            "close": [10.0, 11.0, 20.0, 22.0],
            "high": [11.0, 12.0, 21.0, 23.0],
            "low": [9.0, 10.0, 19.0, 21.0],
            "volume": 1000.0,
        }
    )
    panel = PricePanel.from_frame(frame)
    store = ColumnStore(panel)
    apply_cross_section(
        panel,
        store,
        [{"source_col": "close", "method": "rank", "output_col": "rank", "pct_col": "percentile", "count_col": "n"}],
    )
    before = {name: values.copy() for name, values in store.columns.items()}
    debug = project_panel_stock(panel, store, "000001.SZ")
    assert debug["rank"].tolist() == [2.0, 2.0]
    assert debug["n"].tolist() == [2.0, 2.0]
    assert debug["panel_population_count"].tolist() == [2, 2]
    assert set(debug.stock_code) == {"000001.SZ"}
    for name, values in before.items():
        np.testing.assert_array_equal(store.column(name), values)
    result = SimpleNamespace(payload=SimpleNamespace(decision_artifacts=SimpleNamespace(panel_debug_df=debug)))
    report = write_panel_debug(result, "000001.SZ", tmp_path)
    assert report["row_count"] == 2
    assert (tmp_path / "panel_debug.csv").is_file()
    public = project_panel_debug(report)
    assert "csv_path" not in public
    assert public["rows"][0]["rank"] == 2
    assert project_panel_debug(public) == public
    assert project_panel_stock(panel, store, "999999.SZ").empty


def test_panel_debug_request_does_not_change_mode_or_universe():
    request = {"requirement": "deterministic rules", "start_date": "20250102", "end_date": "20250331", "min_return": 0}
    ordinary = normalize_request(request)
    selected = normalize_request({**request, "panel_debug_stock": "000001.SZ"})
    assert {key: value for key, value in selected.items() if key != "panel_debug_stock"} == ordinary
    assert "single_stock_code" not in selected
    with pytest.raises(ValueError, match="panel"):
        normalize_request(
            {
                **request,
                "run_mode": "single",
                "min_return": None,
                "single_stock_code": "000001.SZ",
                "panel_debug_stock": "000001.SZ",
            }
        )


def test_panel_debug_projection_is_bounded_and_omits_private_fields():
    record = {
        "status": "available",
        "stock_code": "000001.SZ",
        "csv_path": "private.csv",
        "row_count": 205,
        "column_count": 2,
        "columns": ["value", "__private"],
        "rows": [{"value": float("inf"), "__private": "secret"}] * 205,
    }
    public = project_panel_debug(record)
    assert public["columns"] == ["value"]
    assert len(public["rows"]) == 200
    assert all(row == {"value": None} for row in public["rows"])
    assert project_panel_debug({**record, "stock_code": "private_file.py"}) == {}


def test_panel_debug_end_to_end_preserves_financial_metrics(tmp_path, monkeypatch):
    from app.offline_smoke_service import (
        OFFLINE_SMOKE_BENCHMARK_CODE,
        build_offline_smoke_panel,
        materialize_offline_smoke_data,
    )
    from tools.agent_strategy_backtest import run_agent_strategy_backtest

    data = tmp_path / "data"
    materialize_offline_smoke_data(data)
    source_path = sorted((data / "prices").glob("*.csv"), key=lambda p: str(p).casefold())[0]
    second = pd.read_csv(source_path)
    second["stock_code"] = "300002.SZ"
    for name in ("open", "high", "low", "close"):
        second[name] *= 1.2
    second.to_csv(data / "prices/300002.SZ.csv", index=False)
    stocks = pd.read_csv(data / "stock_basic.csv")
    pd.concat(
        [stocks, pd.DataFrame({"stock_code": ["300002.SZ"], "stock_name": ["OFFLINE_SECOND"]})], ignore_index=True
    ).to_csv(data / "stock_basic.csv", index=False)
    panel_path = data / "panel.parquet"
    build_offline_smoke_panel(data, panel_path)
    monkeypatch.setenv("LOCAL_DATA_DIR", str(data))
    monkeypatch.setenv("BENCHMARK_CODE", OFFLINE_SMOKE_BENCHMARK_CODE)
    monkeypatch.setenv("BENCHMARK_SOURCE_CODES", OFFLINE_SMOKE_BENCHMARK_CODE)
    prices = pd.read_parquet(panel_path, columns=["stock_code", "trade_date"])
    symbol = sorted(prices.stock_code.unique(), key=str.casefold)[0]
    arguments = dict(
        module_or_path="strategy_library.builtin.offline_smoke",
        start_time="20250102",
        end_time="20250331",
        panel_path=str(panel_path),
        allow_outside_generated=True,
        extra_overrides={
            "run.run_mode": "curve",
            "portfolio.engine": "slot_broker",
            "backtest.universe_prefixes": "",
            "run.signal_available_at": "after_close",
            "run.exec_buy_timing": "next_open",
            "run.exec_sell_timing": "next_open",
            "run.exec_shift_t1": True,
            "run.exec_allow_intraday": False,
            "run.exec_allow_after_hours_fixed_price_sell": False,
        },
    )
    ordinary = run_agent_strategy_backtest(**arguments, output_dir=tmp_path / "ordinary")
    debug = run_agent_strategy_backtest(**arguments, output_dir=tmp_path / "debug", panel_debug_stock=symbol)
    assert ordinary["ok"], ordinary.get("reason")
    assert debug["ok"], debug.get("reason")
    for name in ("cum_return", "actual_segment_trade_count", "final_net_value", "max_drawdown"):
        assert debug["metrics"][name] == ordinary["metrics"][name]
    assert debug["panel_debug"]["status"] == "available"
    assert debug["request"]["stock_code_list"] == []
    frame = pd.read_csv(tmp_path / "debug/panel_debug.csv")
    assert frame["panel_population_count"].max() > 1
    assert set(frame.stock_code) == {symbol}
