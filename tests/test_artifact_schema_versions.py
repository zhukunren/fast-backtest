from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from backtest.reporting.artifact_outputs import write_run_result_outputs
from core.artifact_schema import (
    DAILY_HOLDINGS_SCHEMA_VERSION,
    MARKET_STATE_SCHEMA_VERSION,
    NET_VALUE_SCHEMA_VERSION,
    TRADES_SCHEMA_VERSION,
)
from web.exporter import (
    build_daily_holdings_payload,
    build_market_state_payload,
    build_net_value_payload,
    build_trades_payload,
)
from tests_support.run_result_factory import curve_result, vectorized_execution


def _result_with_curve():
    values = [1.0, 1.04, 1.08, 1.05, 1.0, 0.96]
    curve = pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-02", periods=len(values), freq="D"),
            "sum_net_value": values,
        }
    )
    execution = vectorized_execution(
        equity_curve=curve,
        trade_segments_summary_df=pd.DataFrame({"实际交易段交易笔数": [1]}),
        processed_frames={
            "df_1_1": pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SZ"],
                    "direction": ["buy"],
                    "close": [10.0],
                    "shares": [100],
                    "equity": [1000.0],
                    "net_value": [1.0],
                    "effective_position_ratio": [1.0],
                }
            )
        },
    )
    return curve_result(equity_curve=curve, execution=execution)


def test_web_artifacts_include_schema_versions(monkeypatch) -> None:
    monkeypatch.setattr("web.exporter.build_benchmark_curves_from_net_value_payload", lambda payload: {})
    result = _result_with_curve()

    net_value = build_net_value_payload(result)
    trades = build_trades_payload(result)
    daily_holdings = build_daily_holdings_payload(result)
    market_state = build_market_state_payload(result)

    assert net_value is not None
    assert net_value["schema_version"] == NET_VALUE_SCHEMA_VERSION
    assert net_value["artifact_type"] == "net_value"
    assert trades is not None
    assert trades["schema_version"] == TRADES_SCHEMA_VERSION
    assert trades["artifact_type"] == "trades"
    assert daily_holdings is not None
    assert daily_holdings["schema_version"] == DAILY_HOLDINGS_SCHEMA_VERSION
    assert daily_holdings["artifact_type"] == "daily_holdings"
    assert market_state is not None
    assert market_state["schema_version"] == MARKET_STATE_SCHEMA_VERSION
    assert market_state["artifact_type"] == "market_state"


def test_stage_market_state_artifact_includes_schema_version(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("backtest.reporting.artifact_outputs.build_benchmark_curves_from_net_value_payload", lambda payload, cfg=None: {})
    cfg = SimpleNamespace(
        run=SimpleNamespace(fast_pipeline=False, clear_outputs=False),
        portfolio=SimpleNamespace(engine="legacy"),
        paths=SimpleNamespace(
            signal_data=tmp_path / "signal_data",
            return_date=tmp_path / "return_date",
            return_date_with_returns=tmp_path / "return_date_with_returns",
            net_value_unique_date=tmp_path / "net_value_unique_date",
        ),
    )
    result = _result_with_curve()

    write_run_result_outputs(cfg=cfg, result=result)

    payload = json.loads((tmp_path / "market_state.json").read_text(encoding="utf-8"))
    assert payload["artifact_type"] == "market_state"
    assert payload["schema_version"] == MARKET_STATE_SCHEMA_VERSION
