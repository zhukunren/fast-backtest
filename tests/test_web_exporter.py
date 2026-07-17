from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.run_result_factory import curve_result, ledger_execution, vectorized_execution
from web.exporter import (
    build_daily_holdings_payload,
    build_market_state_payload,
    build_position_changes_payload,
    export_run,
)


pytestmark = pytest.mark.integration


def test_build_position_changes_payload_projects_sorted_explicit_risk_events() -> None:
    risk_events = pd.DataFrame(
        [
            {"trigger_date": "2024-01-05", "portfolio": "df_2_1", "reason": "drawdown"},
            {"trigger_date": "2024-01-03", "portfolio": "df_1_1", "reason": "exposure"},
        ]
    )
    result = curve_result(
        execution=vectorized_execution(risk_control_events_df=risk_events),
    )

    payload = build_position_changes_payload(result)

    assert payload is not None
    assert payload["artifact_type"] == "position_changes"
    assert payload["schema_version"] == 2
    assert [item["trigger_date"] for item in payload["records"]] == [
        "2024-01-03",
        "2024-01-05",
    ]


def test_export_run_uses_explicit_run_result(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("web.exporter._web_data_dir", lambda run_id: tmp_path / run_id)
    equity_curve = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "sum_net_value": [1.0, 1.1],
                "slot_01_with_returns_net_value": [1.0, 1.2],
            }
        )
    execution = vectorized_execution(
        equity_curve=equity_curve,
        trade_segments_df=pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SZ"],
                    "盈亏": [0.1],
                }
            ),
        processed_frames={
                "slot_01": pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2024-01-02"]),
                        "stock_code": ["AAA.SZ"],
                        "direction": ["buy"],
                        "close": [10.0],
                        "net_value": [1.0],
                        "position": [1.0],
                    }
                )
            },
    )
    run_result = curve_result(equity_curve=equity_curve, execution=execution)

    out_dir = export_run("result_only", run_result=run_result)

    net_value = json.loads((out_dir / "net_value.json").read_text(encoding="utf-8"))
    trades = json.loads((out_dir / "trades.json").read_text(encoding="utf-8"))
    positions = json.loads((out_dir / "positions.json").read_text(encoding="utf-8"))

    assert net_value["dates"] == ["2024-01-02", "2024-01-03"]
    assert net_value["net_value"] == [1.0, 1.1]
    assert net_value["portfolios"]["slot_01"] == [1.0, 1.2]
    assert trades["records"][0]["stock_code"] == "AAA.SZ"
    assert positions[0]["name"] == "slot_01"
    assert positions[0]["records"][0]["trade_date"] == "2024-01-02"


def test_export_run_accepts_run_result_without_store(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("web.exporter._web_data_dir", lambda run_id: tmp_path / run_id)
    equity_curve = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "sum_net_value": [1.0, 1.05],
            }
        )
    execution = vectorized_execution(
        equity_curve=equity_curve,
        trade_segments_summary_df=pd.DataFrame(
                {
                    "实际交易段交易笔数": [1],
                    "实际交易段平均每笔收益率": [0.05],
                }
            ),
    )
    run_result = curve_result(equity_curve=equity_curve, execution=execution)

    out_dir = export_run("run_result_only", run_result=run_result)

    net_value = json.loads((out_dir / "net_value.json").read_text(encoding="utf-8"))
    trades = json.loads((out_dir / "trades.json").read_text(encoding="utf-8"))

    assert net_value["net_value"] == [1.0, 1.05]
    assert trades["records"][0]["实际交易段交易笔数"] == 1


def test_export_run_writes_market_state_json(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("web.exporter._web_data_dir", lambda run_id: tmp_path / run_id)
    monkeypatch.setattr("web.exporter.build_benchmark_curves_from_net_value_payload", lambda payload: {})
    run_result = curve_result(
        equity_curve=pd.DataFrame(
            {
                "trade_date": pd.date_range("2024-01-02", periods=25, freq="D"),
                "sum_net_value": [1.0 + index * 0.002 for index in range(25)],
            }
        )
    )

    out_dir = export_run("market_state", run_result=run_result)
    payload = json.loads((out_dir / "market_state.json").read_text(encoding="utf-8"))

    assert payload["source"] == "strategy_fallback"
    assert payload["states"]["trend"]
    assert sum(item["day_count"] for item in payload["states"]["trend"]) == 24


def test_build_market_state_payload_classifies_trend_states(monkeypatch) -> None:
    monkeypatch.setattr("web.exporter.build_benchmark_curves_from_net_value_payload", lambda payload: {})
    values = [1.0, 1.04, 1.08, 1.05, 1.00, 0.96]
    run_result = curve_result(
        equity_curve=pd.DataFrame(
            {
                "trade_date": pd.date_range("2024-01-02", periods=len(values), freq="D"),
                "sum_net_value": values,
            }
        )
    )

    payload = build_market_state_payload(run_result, name="demo")

    assert payload is not None
    labels = {item["label"] for item in payload["states"]["trend"] if item["day_count"]}
    assert "上涨市" in labels
    assert "下跌市" in labels


def test_build_market_state_payload_uses_benchmark_when_available(monkeypatch) -> None:
    values = [1.0, 1.04, 1.08, 1.05, 1.00, 0.96]
    monkeypatch.setattr(
        "web.exporter.build_benchmark_curves_from_net_value_payload",
        lambda payload, *, cfg: {
            "benchmark_label": "demo benchmark",
            "benchmark_net_value": values,
        },
    )
    run_result = curve_result(
        equity_curve=pd.DataFrame(
            {
                "trade_date": pd.date_range("2024-01-02", periods=len(values), freq="D"),
                "sum_net_value": values,
            }
        )
    )

    payload = build_market_state_payload(run_result, name="demo", cfg=object())

    assert payload is not None
    assert payload["source"] == "benchmark"
    assert payload["benchmark_label"] == "demo benchmark"


def test_build_daily_holdings_payload_expands_slot_like_fields() -> None:
    run_result = curve_result(
        execution=vectorized_execution(
            processed_frames={
                "df_1_1": pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                        "stock_code": ["AAA.SZ", "AAA.SZ"],
                        "stock_name": ["Alpha", "Alpha"],
                        "direction": ["buy", ""],
                        "buy_price": [10.0, 10.0],
                        "close": [10.0, 12.0],
                        "shares": [1000, 1000],
                        "equity": [10000.0, 12000.0],
                        "net_value": [1.0, 1.2],
                        "utilization_rate_raw": [1.0, 1.0],
                        "effective_position_ratio": [1.0, 0.75],
                    }
                )
            }
        )
    )

    payload = build_daily_holdings_payload(run_result)

    assert payload is not None
    assert payload["dates"] == ["2024-01-02", "2024-01-03"]
    assert payload["holdings_by_date"]["2024-01-02"] == [
        {
            "slot": "1-1",
            "code": "AAA.SZ",
            "name": "Alpha",
            "dir": "buy",
            "close": 10.0,
            "shares": 1000,
            "original_shares": 1000,
            "shares_scaled": False,
            "holding_value": 10000.0,
            "cost_price": 10.0,
            "cost_value": 10000.0,
            "unrealized_pnl": 0.0,
            "unrealized_pnl_pct": 0.0,
            "nv": 1.0,
            "utilization_rate": None,
            "effective_position_ratio": 1.0,
        }
    ]
    assert payload["holdings_by_date"]["2024-01-03"] == [
        {
            "slot": "1-1",
            "code": "AAA.SZ",
            "name": "Alpha",
            "dir": "",
            "close": 12.0,
            "shares": 750,
            "original_shares": 1000,
            "shares_scaled": True,
            "holding_value": 9000.0,
            "cost_price": 10.0,
            "cost_value": 7500.0,
            "unrealized_pnl": 1500.0,
            "unrealized_pnl_pct": 0.2,
            "nv": 1.2,
            "utilization_rate": None,
            "effective_position_ratio": 0.75,
        }
    ]
    assert payload["summary_by_date"]["2024-01-02"] == {
        "net_value": 1.0,
        "asset": 10000.0,
        "cash": 0.0,
        "position_value": 10000.0,
        "cum_pnl": 0.0,
        "daily_pnl": 0.0,
        "realized_pnl": 0.0,
        "unrealized_pnl": 0.0,
        "daily_return": 0.0,
        "holding_count": 1,
    }
    assert payload["summary_by_date"]["2024-01-03"] == {
        "net_value": 1.2,
        "asset": 12000.0,
        "cash": 3000.0,
        "position_value": 9000.0,
        "cum_pnl": 2000.0,
        "daily_pnl": 2000.0,
        "realized_pnl": 500.0,
        "unrealized_pnl": 1500.0,
        "daily_return": 0.2,
        "holding_count": 1,
    }


def test_build_daily_holdings_payload_supports_broker_snapshots() -> None:
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "sum_net_value": [1.0, 0.95],
            "utilization_rate": [1.0, 1.0],
            "effective_position_ratio": [1.0, 0.5],
        }
    )
    snapshots = (
        {
            "trade_date": "2024-01-02",
            "positions": [{"stock_code": "AAA.SZ", "qty": 100, "close": 10.0}],
        },
        {
            "trade_date": "2024-01-03",
            "positions": [{"stock_code": "AAA.SZ", "qty": 100, "close": 12.0}],
        },
    )
    execution = ledger_execution(equity_curve=merged_df, daily_position_snapshots=snapshots)
    run_result = curve_result(equity_curve=merged_df, engine_id="broker", execution=execution)

    payload = build_daily_holdings_payload(run_result)

    assert payload is not None
    assert payload["dates"] == ["2024-01-02", "2024-01-03"]
    assert payload["holdings_by_date"]["2024-01-02"] == [
        {
            "slot": "组合",
            "code": "AAA.SZ",
            "name": "",
            "dir": "",
            "close": 10.0,
            "shares": 100,
            "original_shares": 100,
            "shares_scaled": False,
            "holding_value": 1000.0,
            "cost_price": None,
            "cost_value": None,
            "unrealized_pnl": None,
            "unrealized_pnl_pct": None,
            "nv": 1.0,
            "utilization_rate": 1.0,
            "effective_position_ratio": 1.0,
        }
    ]
    assert payload["holdings_by_date"]["2024-01-03"] == [
        {
            "slot": "组合",
            "code": "AAA.SZ",
            "name": "",
            "dir": "",
            "close": 12.0,
            "shares": 50,
            "original_shares": 100,
            "shares_scaled": True,
            "holding_value": 600.0,
            "cost_price": None,
            "cost_value": None,
            "unrealized_pnl": None,
            "unrealized_pnl_pct": None,
            "nv": 0.95,
            "utilization_rate": 1.0,
            "effective_position_ratio": 0.5,
        }
    ]
    assert payload["summary_by_date"]["2024-01-02"] == {
        "net_value": 1.0,
        "asset": None,
        "cash": None,
        "position_value": 1000.0,
        "cum_pnl": None,
        "daily_pnl": None,
        "realized_pnl": None,
        "unrealized_pnl": None,
        "daily_return": None,
        "holding_count": 1,
    }
    assert payload["summary_by_date"]["2024-01-03"] == {
        "net_value": 0.95,
        "asset": None,
        "cash": None,
        "position_value": 600.0,
        "cum_pnl": None,
        "daily_pnl": None,
        "realized_pnl": None,
        "unrealized_pnl": None,
        "daily_return": None,
        "holding_count": 1,
    }


def test_build_daily_holdings_payload_ignores_dataframe_attrs_on_slot_frames() -> None:
    df_1_1 = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
            "stock_name": ["Alpha"],
            "direction": ["buy"],
            "buy_price": [10.0],
            "close": [10.0],
            "shares": [1000],
            "equity": [10000.0],
            "net_value": [1.0],
            "utilization_rate_raw": [1.0],
            "effective_position_ratio": [1.0],
        }
    )
    df_2_1 = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["BBB.SZ"],
            "stock_name": ["Beta"],
            "direction": ["buy"],
            "buy_price": [20.0],
            "close": [20.0],
            "shares": [500],
            "equity": [10000.0],
            "net_value": [1.0],
            "utilization_rate_raw": [1.0],
            "effective_position_ratio": [1.0],
        }
    )
    df_1_1.attrs["slot_fills_df"] = pd.DataFrame({"trade_date": ["2024-01-02"], "qty": [1000]})
    df_1_1.attrs["slot_orders_df"] = pd.DataFrame({"trade_date": ["2024-01-02"], "qty": [1000]})
    df_2_1.attrs["slot_fills_df"] = pd.DataFrame({"trade_date": ["2024-01-02"], "qty": [500]})
    df_2_1.attrs["slot_orders_df"] = pd.DataFrame({"trade_date": ["2024-01-02"], "qty": [500]})

    run_result = curve_result(
        execution=vectorized_execution(
            processed_frames={
                "df_1_1": df_1_1,
                "df_2_1": df_2_1,
            }
        )
    )

    payload = build_daily_holdings_payload(run_result)

    assert payload is not None
    assert payload["dates"] == ["2024-01-02"]
    assert payload["summary_by_date"]["2024-01-02"]["holding_count"] == 2
    assert [row["code"] for row in payload["holdings_by_date"]["2024-01-02"]] == ["AAA.SZ", "BBB.SZ"]


def test_build_daily_holdings_payload_skips_zero_exposure_transition_rows() -> None:
    run_result = curve_result(
        execution=vectorized_execution(
            processed_frames={
                "df_1_1": pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                        "stock_code": ["AAA.SZ", "AAA.SZ"],
                        "stock_name": ["Alpha", "Alpha"],
                        "direction": ["buy", ""],
                        "close": [10.0, 10.5],
                        "shares": [0, 1000],
                        "position_value_abs": [0.0, 10500.0],
                        "equity": [10000.0, 10500.0],
                        "net_value": [1.0, 1.05],
                        "utilization_rate_raw": [0.0, 1.0],
                        "effective_position_ratio": [0.0, 1.0],
                    }
                )
            }
        )
    )

    payload = build_daily_holdings_payload(run_result)

    assert payload is not None
    assert "2024-01-02" not in payload["holdings_by_date"]
    assert payload["summary_by_date"]["2024-01-02"]["holding_count"] == 0
    assert payload["holdings_by_date"]["2024-01-03"][0]["code"] == "AAA.SZ"


def test_build_daily_holdings_payload_counts_each_slot_once_per_day() -> None:
    run_result = curve_result(
        execution=vectorized_execution(
            processed_frames={
                "df_1_1": pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2024-01-02", "2024-01-02"]),
                        "stock_code": ["AAA.SZ", "BBB.SZ"],
                        "stock_name": ["Alpha", "Beta"],
                        "direction": ["sell", "buy"],
                        "buy_price": [10.0, None],
                        "close": [10.0, 12.0],
                        "shares": [0, 0],
                        "cash": [10000.0, 10000.0],
                        "position_value_abs": [0.0, 0.0],
                        "equity": [10000.0, 10000.0],
                        "net_value": [1.0, 1.0],
                        "utilization_rate": [0.0, 0.0],
                        "effective_position_ratio": [0.0, 0.0],
                    }
                ),
                "df_2_1": pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2024-01-02"]),
                        "stock_code": ["CCC.SZ"],
                        "stock_name": ["Gamma"],
                        "direction": [""],
                        "buy_price": [20.0],
                        "close": [20.0],
                        "shares": [500],
                        "cash": [0.0],
                        "position_value_abs": [10000.0],
                        "equity": [10000.0],
                        "net_value": [1.0],
                        "utilization_rate": [1.0],
                        "effective_position_ratio": [1.0],
                    }
                ),
            }
        )
    )

    payload = build_daily_holdings_payload(run_result)

    assert payload is not None
    assert payload["holdings_by_date"]["2024-01-02"] == [
        {
            "slot": "2-1",
            "code": "CCC.SZ",
            "name": "Gamma",
            "dir": "",
            "close": 20.0,
            "shares": 500,
            "original_shares": 500,
            "shares_scaled": False,
            "holding_value": 10000.0,
            "cost_price": 20.0,
            "cost_value": 10000.0,
            "unrealized_pnl": 0.0,
            "unrealized_pnl_pct": 0.0,
            "nv": 1.0,
            "utilization_rate": 1.0,
            "effective_position_ratio": 1.0,
        }
    ]
    assert payload["summary_by_date"]["2024-01-02"] == {
        "net_value": 1.0,
        "asset": 20000.0,
        "cash": 10000.0,
        "position_value": 10000.0,
        "cum_pnl": 0.0,
        "daily_pnl": 0.0,
        "realized_pnl": 0.0,
        "unrealized_pnl": 0.0,
        "daily_return": 0.0,
        "holding_count": 1,
    }


def test_build_daily_holdings_payload_backfills_scaled_shares() -> None:
    run_result = curve_result(
        execution=vectorized_execution(
            processed_frames={
                "df_1_1": pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2024-08-20"]),
                        "stock_code": ["300461.SZ"],
                        "stock_name": ["Alpha"],
                        "direction": [""],
                        "close": [16.93],
                        "shares": [12300],
                        "position_value_abs": [208239.0],
                        "equity": [220188.94717],
                        "net_value": [0.889949],
                        "utilization_rate": [0.8],
                        "utilization_rate_raw": [0.945729],
                        "effective_position_ratio": [0.8],
                    }
                )
            }
        )
    )

    payload = build_daily_holdings_payload(run_result)

    assert payload is not None
    row = payload["holdings_by_date"]["2024-08-20"][0]
    assert row["holding_value"] == 176151.16
    assert row["shares"] == 10405
    assert row["original_shares"] == 12300
    assert row["shares_scaled"] is True


def test_build_daily_holdings_payload_uses_fills_for_cost_and_realized_pnl() -> None:
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "sum_net_value": [1.0, 1.26],
            "equity": [10000.0, 12600.0],
            "cash": [0.0, 8400.0],
            "position_value": [10000.0, 4200.0],
        }
    )
    snapshots = (
        {
            "trade_date": "2024-01-02",
            "positions": [{"stock_code": "AAA.SZ", "qty": 1000, "close": 10.0}],
        },
        {
            "trade_date": "2024-01-03",
            "positions": [{"stock_code": "AAA.SZ", "qty": 300, "close": 14.0}],
        },
    )
    fills_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "side": ["buy", "sell"],
            "qty": [1000, 700],
            "price": [10.0, 12.0],
            "cash_delta": [-10000.0, 8400.0],
            "total_cost": [0.0, 0.0],
        }
    )
    execution = ledger_execution(
        equity_curve=merged_df,
        fills_df=fills_df,
        daily_position_snapshots=snapshots,
    )
    run_result = curve_result(equity_curve=merged_df, engine_id="broker", execution=execution)

    payload = build_daily_holdings_payload(run_result)

    assert payload is not None
    assert payload["holdings_by_date"]["2024-01-03"] == [
        {
            "slot": "组合",
            "code": "AAA.SZ",
            "name": "",
            "dir": "",
            "close": 14.0,
            "shares": 300,
            "original_shares": 300,
            "shares_scaled": False,
            "holding_value": 4200.0,
            "cost_price": 10.0,
            "cost_value": 3000.0,
            "unrealized_pnl": 1200.0,
            "unrealized_pnl_pct": 0.4,
            "nv": 1.26,
            "utilization_rate": None,
            "effective_position_ratio": None,
        }
    ]
    assert payload["summary_by_date"]["2024-01-03"] == {
        "net_value": 1.26,
        "asset": 12600.0,
        "cash": 8400.0,
        "position_value": 4200.0,
        "cum_pnl": 2600.0,
        "daily_pnl": 2600.0,
        "realized_pnl": 1400.0,
        "unrealized_pnl": 1200.0,
        "daily_return": 0.26,
        "holding_count": 1,
    }


def test_export_run_writes_daily_holdings_json(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("web.exporter._web_data_dir", lambda run_id: tmp_path / run_id)
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "sum_net_value": [1.0],
            "utilization_rate": [1.0],
            "effective_position_ratio": [1.0],
        }
    )
    snapshots = (
        {
            "trade_date": "2024-01-02",
            "positions": [{"stock_code": "AAA.SZ", "qty": 100, "close": 10.0}],
        },
    )
    execution = ledger_execution(equity_curve=merged_df, daily_position_snapshots=snapshots)
    run_result = curve_result(equity_curve=merged_df, engine_id="broker", execution=execution)

    out_dir = export_run("broker_holdings", run_result=run_result)

    payload = json.loads((out_dir / "daily_holdings.json").read_text(encoding="utf-8"))
    assert payload["holdings_by_date"]["2024-01-02"][0]["slot"] == "组合"
    assert payload["holdings_by_date"]["2024-01-02"][0]["code"] == "AAA.SZ"
    assert payload["summary_by_date"]["2024-01-02"]["holding_count"] == 1


def test_export_run_rejects_unsupported_result_contract(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("web.exporter._web_data_dir", lambda run_id: tmp_path / run_id)

    with pytest.raises(TypeError, match="requires RunResult"):
        export_run("unsupported_result", run_result=object())
