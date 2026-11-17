from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.session_metadata as metadata_service
from app.session_metadata import (
    read_session_meta_extra,
    read_session_meta_reason,
    read_session_meta_status,
    write_completed_metadata,
    write_completed_metadata_or_fail,
)
from tests_support.run_result_factory import curve_result


@pytest.mark.parametrize("broken", [None, "logger", "metadata", "events", "all"])
def test_publication_reporting_cannot_replace_the_original_error(monkeypatch, broken) -> None:
    original = ValueError("generation publication failed")
    attempts: list[str] = []

    def notify(channel: str) -> None:
        attempts.append(channel)
        if broken in {channel, "all"}:
            raise OSError(f"{channel} unavailable")

    def fail_publication(*args, **kwargs):
        raise original

    def mark_failed(ctx, **kwargs):
        notify("metadata")
        return {"extra": {"status": "failed"}}

    ctx = SimpleNamespace(
        run_id="publication-failure",
        meta=None,
        logger=SimpleNamespace(exception=lambda *args: notify("logger")),
        event_logger=SimpleNamespace(emit=lambda *args, **kwargs: notify("events")),
    )
    monkeypatch.setattr(metadata_service, "write_completed_metadata", fail_publication)
    monkeypatch.setattr(metadata_service, "write_failed_metadata", mark_failed)
    with pytest.raises(ValueError) as raised:
        write_completed_metadata_or_fail(ctx, result=None)
    assert raised.value is original
    assert attempts == ["logger", "metadata", "events"]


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
    result = curve_result(timings_sec={"run_signal_pipeline": 0.31, "merge_net_value": 0.22})

    write_completed_metadata(ctx, result=result)

    payload = json.loads((tmp_path / f"{run_id}.json").read_text(encoding="utf-8"))
    assert payload["extra"]["status"] == "completed"
    assert payload["extra"]["stage_timings_sec"] == {"merge_net_value": 0.22, "run_signal_pipeline": 0.31}
    assert payload["duration_sec"] >= 0.0


@pytest.mark.parametrize("mode", ["curve", "assess"])
@pytest.mark.parametrize("writes_outputs", [False, True])
def test_session_projects_observations_before_optional_artifacts(monkeypatch, mode, writes_outputs) -> None:
    from dataclasses import replace
    from unittest.mock import Mock

    import pandas as pd

    from backtest.engines.contracts import resolve_execution
    from backtest.result import RunDiagnostics
    from tests_support.run_result_factory import assess_result, target_weight_execution

    execution = target_weight_execution(
        fills_df=pd.DataFrame({"stock_code": ["AAA.SZ"], "commission": [2.0]}),
        targets_df=pd.DataFrame(),
        intents_df=pd.DataFrame(),
        positions_df=pd.DataFrame(),
    )
    result = (
        curve_result(execution=execution, engine_id="target_weight")
        if mode == "curve"
        else assess_result(execution=execution, engine_id="target_weight")
    )
    result = replace(result, diagnostics=RunDiagnostics(values={"engine": "test"}))
    ctx = SimpleNamespace(
        prepared=SimpleNamespace(
            artifact_policy=SimpleNamespace(writes_outputs=writes_outputs),
            strategy_descriptor=None,
            execution=resolve_execution("target_weight", mode),
        ),
        cfg=SimpleNamespace(run=SimpleNamespace(profile_timing=False)),
        run_id=result.identity.run_id,
        control=None,
        logger=None,
    )
    projected = []

    def publish(**kwargs):
        projected.append(kwargs["result"])
        return kwargs["result"]

    monkeypatch.setattr(metadata_service, "project_run_result_artifacts", publish)
    builder = Mock(wraps=metadata_service.build_result_observations)
    monkeypatch.setattr(metadata_service, "build_result_observations", builder)
    staged = metadata_service.stage_session_result(ctx, result)
    assert builder.call_count == 1
    assert len(projected) == int(writes_outputs)
    assert staged.payload is result.payload
    assert staged.diagnostics.values["engine"] == "test"
    observations = staged.diagnostics.values["iteration_observations"]
    assert observations["selection"]["fill_count"] == 1
    assert observations["cost"]["commission"] == 2.0
    assert "iteration_observations" not in result.diagnostics.values
    if writes_outputs:
        assert projected[0] is staged
