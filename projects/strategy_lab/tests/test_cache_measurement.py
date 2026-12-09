"""Counter snapshots, stage seconds and resource admission have distinct units."""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pytest

from strategy_lab.executor import run_batch
from strategy_lab.reporting import report_run


def test_report_sums_task_deltas_and_keeps_counts_out_of_seconds(tmp_path):
    with sqlite3.connect(tmp_path / "run.sqlite") as db:
        db.execute("CREATE TABLE tasks(task_id TEXT,candidate_id TEXT,seq INT,state TEXT,result_json TEXT)")
        for n in (1, 2):
            db.execute(
                "INSERT INTO tasks VALUES (?,?,?,'done',?)",
                (
                    str(n),
                    str(n),
                    n,
                    json.dumps(
                        {
                            "status": "no_signal",
                            "worker_instance_id": "same-worker",
                            "timings_sec": {
                                "feature": 0.25,
                                "batch_shared_feature_node_count": 12,
                                "batch_shared_parallel_stock_tasks": 3,
                                "batch_shared_parallel_stock_sec": 0.1,
                            },
                            "stage_counts": {"panel_parallel_workers": 2},
                            "stage_bytes": {"panel_parallel_scratch_bytes": n * 1000},
                            "node_cache": {
                                "lifecycle_totals": {"node_hits": n * 3},
                                "task_delta": {"node_hits": 3, "node_entries": 1},
                            },
                            "market_inputs": {"annotation_hits": n},
                            "market_inputs_task_delta": {"annotation_hits": 1},
                            "prefix_index_task_delta": {"hits": 2},
                            "prefix_index_retained_bytes": 1234,
                        }
                    ),
                ),
            )
    report = report_run(tmp_path)
    assert report["timing_totals_sec"] == {"feature": 0.5, "batch_shared_parallel_stock_sec": 0.2}
    assert report["diagnostic_totals"]["batch_shared_feature_node_count"] == 24
    assert report["diagnostic_totals"]["panel_parallel_workers"] == 4
    assert report["stage_bytes_max"] == {"panel_parallel_scratch_bytes": 2000}
    totals = report["cache_task_delta_totals"]
    assert totals["pure_nodes"] == {"node_hits": 6}
    assert totals["market_inputs"] == {"annotation_hits": 2}
    assert totals["prefix_indexes"] == {"hits": 4}
    assert totals["observed_worker_instances"] == 1


@pytest.mark.parametrize("raw,feature", [(0, 32), (400, 0), (300, 128)])
def test_explicit_cache_budgets_leave_transient_headroom(tmp_path, raw, feature):
    with pytest.raises(ValueError, match="raw.*feature.*quarter"):
        run_batch(
            tmp_path / "batch",
            tmp_path / "profile",
            tmp_path / "run",
            worker_memory_mb=512,
            raw_cache_mb=raw,
            feature_cache_mb=feature,
        )


@pytest.mark.parametrize("windows", [True, False])
def test_private_guard_uses_committed_bytes_without_scanning_windows_working_sets(monkeypatch, windows):
    from strategy_lab import executor

    calls = []

    class Process:
        def children(self, recursive):
            return [self]

        def memory_info(self):
            return SimpleNamespace(rss=10, **({"private": 30} if windows else {}))

        def memory_full_info(self):
            calls.append("scan")
            return SimpleNamespace(rss=10, uss=8)

    monkeypatch.setattr(executor.psutil, "Process", lambda pid: Process())
    assert executor.private_bytes(123) == (60 if windows else 16)
    assert calls == ([] if windows else ["scan", "scan"])
