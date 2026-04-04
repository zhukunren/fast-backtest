from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.results import PortfolioArtifacts, PortfolioRunResult, PortfolioStageResult
from web.exporter import export_run


pytestmark = pytest.mark.integration


def test_export_run_prefers_explicit_artifacts(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("web.exporter._web_data_dir", lambda run_id: tmp_path / run_id)
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "sum_net_value": [1.0, 1.1],
                "slot_01_with_returns_net_value": [1.0, 1.2],
            }
        ),
        stage=PortfolioStageResult(
            trade_segments_df=pd.DataFrame(
                {
                    "trade_date": pd.to_datetime(["2024-01-02"]),
                    "stock_code": ["AAA.SZ"],
                    "盈亏": [0.1],
                }
            ),
            return_date_with_returns_dict={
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
        ),
    )

    out_dir = export_run("artifacts_only", artifacts=artifacts)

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
    artifacts = PortfolioArtifacts(
        merged_df=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "sum_net_value": [1.0, 1.05],
            }
        ),
        stage=PortfolioStageResult(
            trade_segments_summary_df=pd.DataFrame(
                {
                    "实际交易段交易笔数": [1],
                    "实际交易段平均每笔收益率": [0.05],
                }
            ),
        ),
    )
    run_result = PortfolioRunResult(
        mode="curve",
        data=artifacts.merged_df,
        artifacts=artifacts,
        final_net_value=1.05,
        max_drawdown=0.0,
    )

    out_dir = export_run("run_result_only", run_result=run_result)

    net_value = json.loads((out_dir / "net_value.json").read_text(encoding="utf-8"))
    trades = json.loads((out_dir / "trades.json").read_text(encoding="utf-8"))

    assert net_value["net_value"] == [1.0, 1.05]
    assert trades["records"][0]["实际交易段交易笔数"] == 1


def test_export_run_rejects_missing_artifacts(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("web.exporter._web_data_dir", lambda run_id: tmp_path / run_id)
    run_result = PortfolioRunResult(
        mode="curve",
        data=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "sum_net_value": [1.0, 1.05],
            }
        ),
        artifacts=None,
        final_net_value=1.05,
        max_drawdown=0.0,
    )

    try:
        export_run("missing_artifacts", run_result=run_result)
    except ValueError as exc:
        assert "artifacts" in str(exc)
    else:
        raise AssertionError("missing artifacts should fail fast")
