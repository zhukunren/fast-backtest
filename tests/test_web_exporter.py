from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.artifacts import PortfolioArtifacts
from web.exporter import export_run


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
