from __future__ import annotations

import base64
import os
import pickle
import time
from dataclasses import replace

import psutil
import pytest

from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment
from config import apply_config_overrides, get_config
from data.batch_panel_inputs import market_input_files, market_input_stamp
from tools import multi_strategy_backtest as batch
from tools._support.strategies.strategy_batch_ledger import source_hash
from tools._support.strategies.strategy_batch_runner import BatchWorker


@pytest.fixture
def resident_setup(tmp_path, monkeypatch):
    sample = tmp_path / "data"
    materialize_offline_smoke_data(sample)
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")
    with offline_smoke_environment(sample, output_root=tmp_path / "run"):
        cfg = apply_config_overrides(
            get_config(reload=True),
            {
                "panel.daily_fields": (),
                "run.exec_sell_timing": "next_open",
                "run.exec_allow_after_hours_fixed_price_sell": False,
            },
        )
        cfg = replace(cfg, performance=replace(cfg.performance, kernel_threads=1))
        yield {
            "config": base64.b64encode(pickle.dumps(cfg)).decode("ascii"),
            "parent_pid": os.getpid(),
            "parent_created": psutil.Process().create_time(),
            "data_stamp": market_input_stamp(market_input_files(cfg)),
            "keep_artifacts": False,
            "artifact_policy": "none",
            "reuse_panel": True,
            "market_root": str(tmp_path / "mapped"),
            "market_bytes": 64 * 1024**2,
            "output_root": str(tmp_path / "work"),
        }


def _job(path, task_id):
    return {"id": task_id, "module": str(path), "source_path": str(path), "source_sha256": source_hash(path)}


def _finish(worker, timeout=30):
    deadline = time.monotonic() + timeout + 3
    while time.monotonic() < deadline:
        result = worker.poll(timeout)
        if result is not None:
            worker.job = None
            return result
        time.sleep(0.02)
    pytest.fail("worker result was not received")


@pytest.mark.integration
def test_worker_reuses_only_market_inputs_and_reloads_strategy_state(resident_setup, tmp_path):
    original = (batch.ROOT / "strategy_library/builtin/offline_smoke.py").read_text(encoding="utf-8")
    original = original.replace("class Strategy(BaseStrategy):", "_calls = 0\n\n\nclass Strategy(BaseStrategy):")
    original = original.replace(
        "        return FeatureBatch(",
        "        global _calls\n        _calls += 1\n        if _calls != 1:\n            raise ValueError('strategy module state leaked')\n        return FeatureBatch(",
    )
    first = tmp_path / "alpha.py"
    second = tmp_path / "beta.py"
    first.write_text(original, encoding="utf-8")
    second.write_text(original.replace('"fixture_holding_period": 5', '"fixture_holding_period": 7'), encoding="utf-8")
    worker = BatchWorker(
        slot=0, setup=resident_setup, directory=tmp_path / "worker", memory_bytes=1024**3, batch_api=batch
    )
    try:
        results = []
        for i, path in enumerate((first, first, second), 1):
            worker.submit(_job(path, i))
            result = _finish(worker)
            assert result["status"] == "completed", result.get("error")
            results.append(result)
        # Windows venv launchers can own a different PID from the interpreter.
        assert len({item["worker"]["pid"] for item in results}) == 1
        assert psutil.pid_exists(results[0]["worker"]["pid"])
        assert results[0]["final_net_value"] == results[1]["final_net_value"]
        assert results[2]["final_net_value"] != results[0]["final_net_value"]
        assert results[2]["worker"]["market_inputs"]["hits"] == 2
        assert results[2]["worker"]["market_inputs"]["misses"] == 1
    finally:
        worker.close()
    assert worker.process.poll() is not None


@pytest.mark.integration
@pytest.mark.parametrize("times_out", [True, False], ids=["timeout", "exit_without_result"])
def test_worker_failure_reports_exit_and_reaps_owned_process(resident_setup, tmp_path, times_out):
    path = tmp_path / "stop.py"
    path.write_text("while True:\n    pass\n" if times_out else "raise SystemExit(7)\n", encoding="utf-8")
    worker = BatchWorker(
        slot=0, setup=resident_setup, directory=tmp_path / "worker", memory_bytes=1024**3, batch_api=batch
    )
    try:
        worker.submit(_job(path, 1))
        result = _finish(worker, timeout=0.1 if times_out else 30)
        assert result["module"] == str(path)
        assert result["status"] == ("timeout" if times_out else "failed")
        assert result["timed_out"] is times_out
        assert result["exit_code"] == worker.process.returncode
        if not times_out:
            assert result["exit_code"] == 7
        assert worker.process.poll() is not None
    finally:
        worker.close()


@pytest.mark.integration
def test_worker_rejects_source_changed_since_submission(resident_setup, tmp_path):
    path = tmp_path / "changed.py"
    path.write_text("value = 1\n", encoding="utf-8")
    job = _job(path, 1)
    path.write_text("raise RuntimeError('changed code executed')\n", encoding="utf-8")
    worker = BatchWorker(
        slot=0, setup=resident_setup, directory=tmp_path / "worker", memory_bytes=1024**3, batch_api=batch
    )
    try:
        worker.submit(job)
        result = _finish(worker)
        assert result["status"] == "failed"
        assert "source changed" in result["error"]
    finally:
        worker.close()
