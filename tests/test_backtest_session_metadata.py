from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.session_metadata import (
    read_session_meta_extra,
    read_session_meta_reason,
    read_session_meta_status,
    write_completed_metadata,
)
from backtest.results import PortfolioRunResult


def test_read_session_meta_helpers_return_extra_reason_and_status() -> None:
    meta = {"extra": {"status": "failed", "reason": "config_validation: missing field", "keep": 1}}

    extra = read_session_meta_extra(meta)

    assert extra["status"] == "failed"
    assert extra["reason"] == "config_validation: missing field"
    assert read_session_meta_status(meta) == "failed"
    assert read_session_meta_reason(meta) == "config_validation: missing field"


def test_read_session_meta_helpers_fall_back_to_defaults() -> None:
    assert read_session_meta_extra(None) == {}
    assert read_session_meta_extra({"extra": "bad"}) == {}
    assert read_session_meta_status({}, default="running") == "running"
    assert read_session_meta_reason({}, default="backtest_session_failed") == "backtest_session_failed"


def test_completed_metadata_includes_stage_timings(tmp_path: Path) -> None:
    run_id = "profile_run"
    ctx = SimpleNamespace(
        meta={"extra": {"status": "running"}},
        run_meta_dir=tmp_path,
        run_id=run_id,
        start_ts=time.time() - 1.0,
        logger=logging.getLogger("test_completed_metadata_includes_stage_timings"),
    )
    result = PortfolioRunResult(
        mode="curve",
        data=pd.DataFrame(),
        stage_timings_sec={"run_signal_pipeline": 0.31, "merge_net_value": 0.22},
    )

    write_completed_metadata(ctx, result=result)

    payload = json.loads((tmp_path / f"{run_id}.json").read_text(encoding="utf-8"))
    assert payload["extra"]["status"] == "completed"
    assert payload["extra"]["stage_timings_sec"] == {
        "merge_net_value": 0.22,
        "run_signal_pipeline": 0.31,
    }
    assert payload["duration_sec"] >= 0.0
