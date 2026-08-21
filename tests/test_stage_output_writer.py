from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.reporting.artifact_outputs import write_run_result_outputs
from backtest.reporting.stage_outputs import write_execution_outputs
from backtest.pipeline_result import TradeSegmentsBuildResult
from tests_support.run_result_factory import (
    curve_result,
    ledger_execution,
    signal_artifacts,
    vectorized_execution,
)


def _make_cfg(tmp_path: Path, *, engine: str) -> object:
    return SimpleNamespace(
        run=SimpleNamespace(fast_pipeline=False),
        portfolio=SimpleNamespace(engine=engine),
        paths=SimpleNamespace(
            signal_data=tmp_path / "signal_data",
            return_date=tmp_path / "return_date",
            return_date_with_returns=tmp_path / "return_date_with_returns",
            net_value_unique_date=tmp_path / "net_value_unique_date",
        ),
    )


def test_stage_output_writer_persists_vectorized_stage_outputs(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, engine="legacy")
    execution = vectorized_execution(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.02]}),
        trading_frames={"df_1_1": pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]})},
        processed_frames={
            "df_1_1": pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "net_value": [1.01]})
        },
        trade_segments_summary_df=pd.DataFrame({"实际交易段交易笔数": [1]}),
        risk_control_summary_df=pd.DataFrame({"portfolio": ["df_1_1"], "max_drawdown": [-0.1]}),
        risk_control_events_df=pd.DataFrame({"portfolio": ["df_1_1"], "duration_days": [1]}),
    )

    write_execution_outputs(cfg=cfg, execution=execution)

    assert (cfg.paths.return_date / "df_1_1.csv").exists()
    assert (cfg.paths.return_date_with_returns / "df_1_1_with_returns.csv").exists()
    assert (cfg.paths.net_value_unique_date / "merged_net_value_with_sum.csv").exists()
    assert (cfg.paths.net_value_unique_date / "trade_segments_summary.csv").exists()
    assert (cfg.paths.net_value_unique_date / "risk_control_summary.csv").exists()
    assert (cfg.paths.net_value_unique_date / "risk_control_events.csv").exists()


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
def test_stage_output_writer_overwrites_stale_ledger_fill_outputs(tmp_path: Path, engine: str) -> None:
    cfg = _make_cfg(tmp_path, engine=engine)
    fills_path = cfg.paths.net_value_unique_date / "portfolio_fills.csv"
    fills_path.parent.mkdir(parents=True, exist_ok=True)
    fills_path.write_text("stale,data\n1,2\n", encoding="utf-8")

    execution = ledger_execution(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        orders_df=pd.DataFrame(),
        fills_df=pd.DataFrame(),
    )

    write_execution_outputs(cfg=cfg, execution=execution)

    assert fills_path.exists()
    assert fills_path.stat().st_size <= 2
    assert (cfg.paths.net_value_unique_date / "portfolio_orders.csv").exists()


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
def test_stage_output_writer_persists_portfolio_daily_state_csv(tmp_path: Path, engine: str) -> None:
    cfg = _make_cfg(tmp_path, engine=engine)
    daily_state_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "active_position_count": [1],
            "active_symbols": ["AAA.SZ"],
            "buying_power": [1000.0],
        }
    )
    execution = ledger_execution(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        orders_df=pd.DataFrame(),
        fills_df=pd.DataFrame(),
        daily_state_df=daily_state_df,
    )

    write_execution_outputs(cfg=cfg, execution=execution)

    out_df = pd.read_csv(cfg.paths.net_value_unique_date / "portfolio_daily_state.csv")
    assert out_df["active_position_count"].tolist() == [1]
    assert out_df["active_symbols"].tolist() == ["AAA.SZ"]


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
def test_stage_output_writer_persists_portfolio_rejections_csv(tmp_path: Path, engine: str) -> None:
    cfg = _make_cfg(tmp_path, engine=engine)
    rejections_df = pd.DataFrame(
        [{"order_id": "order_1", "status": "skipped", "reason": "limit_locked"}]
    )
    execution = ledger_execution(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        orders_df=pd.DataFrame(),
        fills_df=pd.DataFrame(),
        rejections_df=rejections_df,
    )

    write_execution_outputs(cfg=cfg, execution=execution)

    out_df = pd.read_csv(cfg.paths.net_value_unique_date / "portfolio_rejections.csv")
    assert out_df["order_id"].tolist() == ["order_1"]
    assert out_df["reason"].tolist() == ["limit_locked"]


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
def test_stage_output_writer_persists_risk_fills_into_portfolio_fills_csv(tmp_path: Path, engine: str) -> None:
    cfg = _make_cfg(tmp_path, engine=engine)
    fills_df = pd.DataFrame(
        [
            {
                "order_id": "order_10",
                "trade_date": "2024-01-03",
                "stock_code": "BBB.SZ",
                "side": "buy",
                "qty": 100,
                "source": "strategy",
            },
            {
                "order_id": "order_2",
                "trade_date": "2024-01-03",
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 100,
                "source": "strategy",
            },
        ]
    )
    risk_fills_df = pd.DataFrame(
        [
            {
                "order_id": "risk_1",
                "trade_date": "2024-01-04",
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 20,
                "source": "risk",
            }
        ]
    )
    execution = ledger_execution(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        orders_df=pd.DataFrame(),
        fills_df=fills_df,
        risk_fills_df=risk_fills_df,
    )

    write_execution_outputs(cfg=cfg, execution=execution)

    out_df = pd.read_csv(cfg.paths.net_value_unique_date / "portfolio_fills.csv")
    assert out_df["order_id"].tolist() == ["order_2", "order_10", "risk_1"]
    assert out_df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ", "AAA.SZ"]
    assert out_df["source"].tolist() == ["strategy", "strategy", "risk"]


@pytest.mark.parametrize("engine", ["broker", "slot_broker"])
def test_stage_output_writer_persists_risk_orders_into_portfolio_orders_csv(tmp_path: Path, engine: str) -> None:
    cfg = _make_cfg(tmp_path, engine=engine)
    orders_df = pd.DataFrame(
        [
            {
                "order_id": "order_10",
                "trade_date": "2024-01-03",
                "stock_code": "BBB.SZ",
                "side": "buy",
                "qty": 100,
                "filled_qty": 100,
                "status": "filled",
                "source": "strategy",
            },
            {
                "order_id": "order_2",
                "trade_date": "2024-01-03",
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 100,
                "filled_qty": 0,
                "status": "skipped",
                "source": "strategy",
            },
        ]
    )
    risk_orders_df = pd.DataFrame(
        [
            {
                "order_id": "risk_1",
                "trade_date": "2024-01-04",
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 20,
                "filled_qty": 20,
                "status": "filled",
                "source": "risk",
            }
        ]
    )
    execution = ledger_execution(
        equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        orders_df=orders_df,
        fills_df=pd.DataFrame(),
        risk_orders_df=risk_orders_df,
    )

    write_execution_outputs(cfg=cfg, execution=execution)

    out_df = pd.read_csv(cfg.paths.net_value_unique_date / "portfolio_orders.csv")
    assert out_df["order_id"].tolist() == ["order_2", "order_10", "risk_1"]
    assert out_df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ", "AAA.SZ"]
    assert out_df["source"].tolist() == ["strategy", "strategy", "risk"]


def test_artifact_output_writer_persists_signal_and_topn_outputs(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path / "pipeline", engine="legacy")
    signals = signal_artifacts(
        backtest_summary_df=pd.DataFrame({"stock_code": ["AAA.SZ"], "交易笔数": [1]}),
        input_report_df=pd.DataFrame({"stock_code": ["AAA.SZ"], "status": ["ok"]}),
        selected_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]}),
        candidate_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]}),
        daily_summary_df=pd.DataFrame(
            {"trade_date": pd.to_datetime(["2024-01-02"]), "signal_cnt": [1], "candidate_cnt": [1], "top_cnt": [1]}
        ),
        topn_segments=TradeSegmentsBuildResult.from_frames(
            all_trade_dates_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]}),
            report_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"], "status": ["ok"]}),
            topn_trade_segments_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]}),
            topn_trade_segments_summary_df=pd.DataFrame({"TopN后交易段交易笔数": [1]}),
        ),
    )
    result = curve_result(decision_artifacts=signals)

    write_run_result_outputs(cfg=cfg, result=result)

    assert (cfg.paths.signal_data.parent / "backtest_summary.csv").exists()
    assert (cfg.paths.signal_data / "signal_input_report.csv").exists()
    assert (cfg.paths.signal_data / "signal_daily_summary.csv").exists()
    assert (cfg.paths.signal_data / "merged_signals.csv").exists()
    assert (cfg.paths.signal_data / "all_trade_dates.csv").exists()
    assert (cfg.paths.signal_data / "all_trade_dates_report.csv").exists()
    assert (cfg.paths.signal_data / "topn_trade_segments.csv").exists()
    assert (cfg.paths.signal_data / "topn_trade_segments_summary.csv").exists()


def test_artifact_output_writer_preserves_empty_topn_schema_from_candidates(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path / "pipeline", engine="legacy")
    signals = signal_artifacts(
        candidate_df=pd.DataFrame(columns=["trade_date", "stock_code", "score"]),
        daily_summary_df=pd.DataFrame(columns=["trade_date", "signal_cnt", "candidate_cnt", "top_cnt"]),
    )

    write_run_result_outputs(cfg=cfg, result=curve_result(decision_artifacts=signals))

    merged_signals_path = cfg.paths.signal_data / "merged_signals.csv"
    assert merged_signals_path.exists()
    merged_signals_df = pd.read_csv(merged_signals_path)
    assert list(merged_signals_df.columns) == ["trade_date", "stock_code", "score"]


def test_fixed_rebalance_result_does_not_publish_stale_strategy_spec(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path / "fixed", engine="fixed_rebalance")
    stale_spec = cfg.paths.signal_data / "strategy_spec.json"
    stale_spec.parent.mkdir(parents=True, exist_ok=True)
    stale_spec.write_text('{"stale": true}', encoding="utf-8")

    sources = write_run_result_outputs(
        cfg=cfg,
        result=curve_result(engine_id="fixed_rebalance"),
    )

    assert all(source.relative_path != "signal_data/strategy_spec.json" for source in sources)


def test_artifact_output_writer_prints_and_persists_market_state(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setenv("RUN_QUIET", "0")
    monkeypatch.delenv("TAG_LOG_PATH", raising=False)
    monkeypatch.setattr(
        "backtest.reporting.artifact_outputs.build_benchmark_curves_from_net_value_payload",
        lambda payload, *, cfg=None: {},
    )
    cfg = _make_cfg(tmp_path / "pipeline", engine="legacy")
    result = curve_result(
        equity_curve=pd.DataFrame(
            {
                "trade_date": pd.date_range("2024-01-02", periods=6, freq="D"),
                "sum_net_value": [1.0, 1.04, 1.08, 1.05, 1.0, 0.96],
            }
        )
    )

    write_run_result_outputs(cfg=cfg, result=result)

    captured = capsys.readouterr()
    assert "[MARKET_STATE]" in captured.out
    assert "上涨市" in captured.out
    payload = json.loads((cfg.paths.signal_data.parent / "market_state.json").read_text(encoding="utf-8"))
    assert payload["states"]["trend"]


def test_artifact_output_writer_uses_benchmark_market_state_when_available(
    tmp_path: Path,
    monkeypatch,
) -> None:
    values = [1.0, 1.04, 1.08, 1.05, 1.0, 0.96]
    monkeypatch.setattr(
        "backtest.reporting.artifact_outputs.build_benchmark_curves_from_net_value_payload",
        lambda payload, *, cfg=None: {
            "benchmark_label": "demo benchmark",
            "benchmark_net_value": values,
        },
    )
    cfg = _make_cfg(tmp_path / "pipeline", engine="legacy")
    result = curve_result(
        equity_curve=pd.DataFrame(
            {
                "trade_date": pd.date_range("2024-01-02", periods=len(values), freq="D"),
                "sum_net_value": values,
            }
        )
    )

    write_run_result_outputs(cfg=cfg, result=result)

    payload = json.loads((cfg.paths.signal_data.parent / "market_state.json").read_text(encoding="utf-8"))
    assert payload["source"] == "benchmark"
    assert payload["benchmark_label"] == "demo benchmark"
