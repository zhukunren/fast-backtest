"""Run the shipped V1 example and retain its local outputs."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path


def run_sample(workspace: Path) -> dict[str, object]:
    sys.path.insert(0, str(workspace))
    from app.offline_smoke_service import (
        build_offline_smoke_panel,
        materialize_offline_smoke_data,
        offline_smoke_dataset_info,
        run_offline_smoke_backtest,
    )
    from backtest.result import CurvePayload

    panel_dir = workspace / "market-data" / "synthetic-example"
    panel_path = panel_dir / "stock_daily.parquet"
    if not panel_path.is_file():
        panel_dir.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".example-", dir=panel_dir.parent) as temporary:
            candidate = Path(temporary) / "example"
            materialize_offline_smoke_data(candidate)
            build_offline_smoke_panel(candidate, candidate / panel_path.name)
            candidate.rename(panel_dir)

    payload = run_offline_smoke_backtest(panel_path=panel_path).result.payload
    if not isinstance(payload, CurvePayload) or payload.metrics is None or payload.equity_curve is None:
        raise RuntimeError("V1 did not return an example equity curve.")
    if payload.equity_curve.empty:
        raise RuntimeError("V1 returned an empty example equity curve.")

    output = workspace / "output" / "plugin-first-backtest"
    output.mkdir(parents=True, exist_ok=True)
    curve = output / "net_value.csv"
    result = output / "summary.json"
    summary = {
        "status": "completed",
        "sample": offline_smoke_dataset_info(),
        "data_kind": "synthetic",
        "workspace": str(workspace),
        "python": sys.executable,
        "panel": str(panel_path),
        "equity_curve": str(curve),
        "summary": str(result),
        "engine": payload.engine_id,
        "final_net_value": payload.metrics.final_net_value,
        "cumulative_return": payload.metrics.final_net_value - 1.0,
        "max_drawdown": payload.metrics.max_drawdown,
        "trade_count": payload.metrics.actual_segment_trade_count,
    }
    staged_curve = curve.with_suffix(".csv.tmp")
    payload.equity_curve.to_csv(staged_curve, index=False, encoding="utf-8-sig")
    staged_curve.replace(curve)
    encoded = json.dumps(summary, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False)
    staged_result = result.with_suffix(".json.tmp")
    staged_result.write_text(encoded + "\n", encoding="utf-8")
    staged_result.replace(result)
    return summary


if __name__ == "__main__":
    print(json.dumps(run_sample(Path(sys.argv[1]).resolve()), sort_keys=True, ensure_ascii=True))
