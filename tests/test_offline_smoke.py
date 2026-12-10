from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.offline_smoke_service import (
    OFFLINE_SMOKE_BENCHMARK_CODE,
    OFFLINE_SMOKE_STOCK_CODE,
    _offline_manifest_identity,
    build_offline_smoke_panel,
    materialize_offline_smoke_data,
    run_offline_smoke_backtest,
)
from backtest.result import CurvePayload
from core.panel.identity import validate_manifest_identity_contract

pytestmark = [pytest.mark.e2e, pytest.mark.slow]


def test_display_index_fixture_does_not_enter_stock_panel(tmp_path: Path) -> None:
    materialize_offline_smoke_data(tmp_path)
    index = pd.read_csv(tmp_path / f"{OFFLINE_SMOKE_BENCHMARK_CODE}.csv")
    stock = pd.read_csv(tmp_path / "prices" / f"{OFFLINE_SMOKE_STOCK_CODE}.csv")
    pd.testing.assert_frame_equal(index.drop(columns="stock_code"), stock.drop(columns="stock_code"))
    assert index["stock_code"].unique().tolist() == [OFFLINE_SMOKE_BENCHMARK_CODE]
    panel_path = tmp_path / "panel.parquet"
    build_offline_smoke_panel(tmp_path, panel_path)
    panel = pd.read_parquet(panel_path)
    assert panel["stock_code"].unique().tolist() == [OFFLINE_SMOKE_STOCK_CODE]
    assert len(panel) == len(stock)
    manifest = json.loads(panel_path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    validate_manifest_identity_contract(manifest)
    expected = _offline_manifest_identity(manifest)
    manifest["output"] = str(tmp_path / "relocated.parquet")
    manifest["created_at_utc"] = "2030-01-01T00:00:00+00:00"
    manifest["source_config"]["provenance"] = {"path": "different-local-location"}
    assert _offline_manifest_identity(manifest) == expected


def main() -> int:
    run = run_offline_smoke_backtest()
    payload = run.result.payload
    merged = payload.equity_curve if isinstance(payload, CurvePayload) else None

    if merged is None or merged.empty:
        print("[FAIL] offline smoke: merged_df empty")
        return 1
    if "sum_net_value" not in merged.columns:
        print("[FAIL] offline smoke: sum_net_value missing")
        return 1

    print("[OK] offline smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
