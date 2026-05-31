from __future__ import annotations

import json
from pathlib import Path

from tools.v2_stage_perf_report import build_stage_perf_report


def test_v2_stage_perf_report_summarizes_timings(tmp_path: Path) -> None:
    source = tmp_path / "matrix.json"
    source.write_text(
        json.dumps(
            {
                "strategy": "strategies.demo",
                "cases": [
                    {
                        "case_id": "demo_1",
                        "start_time": "20250101",
                        "end_time": "20250131",
                        "runs": {
                            "v2": {
                                "status": "completed",
                                "stage_diagnostics": {
                                    "intent_count": 10,
                                    "order_count": 2,
                                    "fill_count": 1,
                                    "rejection_count": 1,
                                    "v2_native_price_frame_source": "panel:auto",
                                    "stage_timings_sec": {
                                        "v2_native_total_sec": 3.5,
                                        "v2_native_run_engine_sec": 1.25,
                                    },
                                },
                            }
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    payload = build_stage_perf_report(matrix_report=source)

    assert payload["summary"]["case_count"] == 1
    assert payload["summary"]["total_intents"] == 10
    assert payload["summary"]["timing_totals_sec"]["v2_native_total_sec"] == 3.5
    assert payload["rows"][0]["price_frame_source"] == "panel:auto"
