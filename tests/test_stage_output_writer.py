from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.artifact_outputs import write_portfolio_artifact_outputs
from backtest.results import PortfolioStageResult
from backtest.results import PortfolioArtifacts, SignalArtifacts, TradeSegmentsBuildResult
from backtest.stage_outputs import write_portfolio_stage_outputs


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
    stage_result = PortfolioStageResult(
        merged_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.02]}),
        trading_dfs={"df_1_1": pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]})},
        return_date_with_returns_dict={
            "df_1_1": pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "net_value": [1.01]})
        },
        trade_segments_summary_df=pd.DataFrame({"实际交易段交易笔数": [1]}),
        risk_control_summary_df=pd.DataFrame({"portfolio": ["df_1_1"], "max_drawdown": [-0.1]}),
        risk_control_events_df=pd.DataFrame({"portfolio": ["df_1_1"], "duration_days": [1]}),
    )

    write_portfolio_stage_outputs(cfg=cfg, stage_result=stage_result)

    assert (cfg.paths.return_date / "df_1_1.csv").exists()
    assert (cfg.paths.return_date_with_returns / "df_1_1_with_returns.csv").exists()
    assert (cfg.paths.net_value_unique_date / "merged_net_value_with_sum.csv").exists()
    assert (cfg.paths.net_value_unique_date / "trade_segments_summary.csv").exists()
    assert (cfg.paths.net_value_unique_date / "risk_control_summary.csv").exists()
    assert (cfg.paths.net_value_unique_date / "risk_control_events.csv").exists()


def test_stage_output_writer_overwrites_stale_broker_fill_outputs(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path, engine="broker")
    fills_path = cfg.paths.net_value_unique_date / "portfolio_fills.csv"
    fills_path.parent.mkdir(parents=True, exist_ok=True)
    fills_path.write_text("stale,data\n1,2\n", encoding="utf-8")

    stage_result = PortfolioStageResult(
        merged_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
        portfolio_orders_df=pd.DataFrame(),
        portfolio_fills_df=pd.DataFrame(),
    )

    write_portfolio_stage_outputs(cfg=cfg, stage_result=stage_result)

    assert fills_path.exists()
    assert fills_path.stat().st_size <= 2
    assert (cfg.paths.net_value_unique_date / "portfolio_orders.csv").exists()


def test_artifact_output_writer_persists_signal_and_topn_outputs(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path / "pipeline", engine="legacy")
    artifacts = PortfolioArtifacts(
        signals=SignalArtifacts(
            backtest_summary_df=pd.DataFrame({"stock_code": ["AAA.SZ"], "交易笔数": [1]}),
            input_report_df=pd.DataFrame({"stock_code": ["AAA.SZ"], "status": ["ok"]}),
            topn_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]}),
            candidate_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]}),
            daily_summary_df=pd.DataFrame(
                {"trade_date": pd.to_datetime(["2024-01-02"]), "signal_cnt": [1], "candidate_cnt": [1], "top_cnt": [1]}
            ),
        ),
        topn_segments=TradeSegmentsBuildResult.from_frames(
            all_trade_dates_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]}),
            report_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"], "status": ["ok"]}),
            topn_trade_segments_df=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "stock_code": ["AAA.SZ"]}),
            topn_trade_segments_summary_df=pd.DataFrame({"TopN后交易段交易笔数": [1]}),
        ),
    )

    write_portfolio_artifact_outputs(cfg=cfg, artifacts=artifacts)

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
    artifacts = PortfolioArtifacts(
        signals=SignalArtifacts(
            candidate_df=pd.DataFrame(columns=["trade_date", "stock_code", "score"]),
            daily_summary_df=pd.DataFrame(columns=["trade_date", "signal_cnt", "candidate_cnt", "top_cnt"]),
        ),
    )

    write_portfolio_artifact_outputs(cfg=cfg, artifacts=artifacts)

    merged_signals_path = cfg.paths.signal_data / "merged_signals.csv"
    assert merged_signals_path.exists()
    merged_signals_df = pd.read_csv(merged_signals_path)
    assert list(merged_signals_df.columns) == ["trade_date", "stock_code", "score"]
