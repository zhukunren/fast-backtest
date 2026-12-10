from __future__ import annotations

import json

import pytest

from tools._support.strategies.strategy_batch_ledger import BatchLedger


def _modules(root, count):
    for i in range(count):
        path = root / f"strategy_{i:04d}.py"
        path.write_text(f"value = {i}\n", encoding="utf-8")
        yield str(path)


def test_group_commit_rolls_back_if_any_result_is_unowned(tmp_path):
    modules = list(_modules(tmp_path, 3))
    ledger = BatchLedger(tmp_path / "batch.sqlite", identity="fixed", resume=False)
    try:
        ledger.seed(modules, root=tmp_path, resume=False)
        first, second = ledger.claim_many(2)
        assert [first["id"], second["id"]] == [1, 2]
        with pytest.raises(RuntimeError, match="not owned"):
            ledger.complete_many(((1, {"status": "completed"}), (3, {"status": "no_signal"})))
        assert ledger.finished == 0 and list(ledger.results()) == []
        ledger.complete_many(((1, {"status": "completed"}), (2, {"status": "no_signal"})))
        assert ledger.finished == 2
        assert ledger.claim()["id"] == 3
    finally:
        ledger.close()


def test_checkpoint_stays_small_and_results_are_incremental(tmp_path):
    modules = list(_modules(tmp_path, 1000))
    ledger = BatchLedger(tmp_path / "batch.sqlite", identity="fixed", resume=False)
    try:
        ledger.seed(modules, root=tmp_path, resume=False)
        for i in range(1000):
            task = ledger.claim()
            assert task["id"] == i + 1
            ledger.complete(task["id"], {"module": task["module"], "status": "completed"})
        ledger.checkpoint(status="completed")
        checkpoint = tmp_path / "checkpoint.json"
        payload = json.loads(checkpoint.read_text(encoding="utf-8"))
        assert checkpoint.stat().st_size < 1024
        assert payload["completed_count"] == 1000
        assert "results" not in payload and "targets" not in payload
        assert sum(1 for _ in ledger.results()) == 1000
        assert ledger.claim() is None
        with pytest.raises(RuntimeError, match="already committed"):
            ledger.complete(1, {"status": "completed"})
    finally:
        ledger.close()


def test_resume_keeps_completed_and_recovers_interrupted_work(tmp_path):
    modules = list(_modules(tmp_path, 3))
    path = tmp_path / "batch.sqlite"
    ledger = BatchLedger(path, identity="fixed", resume=False)
    ledger.seed(modules, root=tmp_path, resume=False)
    first = ledger.claim()
    ledger.complete(first["id"], {"status": "completed", "module": first["module"]})
    second = ledger.claim()
    ledger.complete(second["id"], {"status": "timeout", "module": second["module"]})
    assert ledger.claim()["id"] == 3
    ledger.close()
    with pytest.raises(ValueError, match="identity changed"):
        BatchLedger(path, identity="changed-config", resume=True)
    resumed = BatchLedger(path, identity="fixed", resume=True)
    try:
        resumed.seed(modules, root=tmp_path, resume=True)
        assert resumed.finished == 2
        assert resumed.claim()["id"] == 3
        resumed.retry_failed()
        assert resumed.finished == 1
        assert resumed.claim()["id"] == 2
    finally:
        resumed.close()


def test_resume_refuses_changed_sources_and_target_sets(tmp_path):
    modules = list(_modules(tmp_path, 2))
    path = tmp_path / "batch.sqlite"
    ledger = BatchLedger(path, identity="fixed", resume=False)
    ledger.seed(modules, root=tmp_path, resume=False)
    ledger.close()
    resumed = BatchLedger(path, identity="fixed", resume=True)
    try:
        with pytest.raises(ValueError, match="target set changed"):
            resumed.seed(modules[:1], root=tmp_path, resume=True)
        (tmp_path / "strategy_0000.py").write_text("value = 'changed'\n", encoding="utf-8")
        with pytest.raises(ValueError, match="strategy manifest changed"):
            resumed.seed(modules, root=tmp_path, resume=True)
    finally:
        resumed.close()


def test_compatible_history_starts_long_tasks_first_without_changing_task_identity(tmp_path):
    modules = list(_modules(tmp_path, 4))
    for name, identity, times in [
        ("same", "frozen", [1.0, 8.0, 80.0, 2.0]),
        ("different", "other", [100.0, 1.0, 1.0, 1.0]),
    ]:
        old = BatchLedger(tmp_path / name / "batch.sqlite", identity=identity, resume=False)
        try:
            old.seed(modules, root=tmp_path, resume=False)
            for task, duration in zip(old.claim_many(4), times, strict=True):
                old.complete(task["id"], {"status": "completed", "worker_duration_sec": duration})
        finally:
            old.close()
    (tmp_path / "strategy_0002.py").write_text("value = 20\n", encoding="utf-8")

    path = tmp_path / "next" / "batch.sqlite"
    ledger = BatchLedger(path, identity="frozen", resume=False)
    try:
        ledger.seed(modules, root=tmp_path, resume=False)
        assert ledger.schedule_from_history() == 3
        selected = ledger.claim_many(4)
        assert [row["id"] for row in selected] == [2, 3, 4, 1]
        assert [row["priority_seconds"] for row in selected] == [8.0, 2.0, 2.0, 1.0]
        ledger.complete(2, {"status": "completed", "module": modules[1], "worker_duration_sec": 8.0})
    finally:
        ledger.close()
    resumed = BatchLedger(path, identity="frozen", resume=True)
    try:
        resumed.seed(modules, root=tmp_path, resume=True)
        assert resumed.finished == 1
        assert [row["id"] for row in resumed.claim_many(4)] == [3, 4, 1]
    finally:
        resumed.close()
