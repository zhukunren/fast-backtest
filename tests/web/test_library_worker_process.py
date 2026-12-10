from __future__ import annotations

import hashlib
import json
import shutil
import threading
import time
from pathlib import Path

import pandas as pd
import pytest

from app.offline_smoke_service import (
    build_offline_smoke_panel,
    materialize_offline_smoke_data,
    offline_smoke_environment,
)
from tests_support.library_owners import library, patch_library
from web.cache.generation import resolve_current_web_cache
from web.library.queue_runtime import run_queued_library_task
from web.library.worker_process import LibraryWorkerProcess
from web.tasks.backtest_queue import WebBacktestQueue, WebWorkerSettings, available_memory_bytes
from web.tasks.coordinator import SharedProgressState, SQLiteTaskStore
from web.tasks.lease import task_lease_scope

pytestmark = pytest.mark.integration


def _register_fixture_deployment(root):
    entries = [
        {"path": str(path.resolve()), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        for path in sorted(root.glob("*/strategy.py"), key=lambda path: str(path).casefold())
    ]
    (root / "deployment.json").write_text(json.dumps({"version": 1, "trusted_sources": entries}), encoding="utf-8")


def _offline_library(tmp_path, monkeypatch, names=("alpha", "beta")):
    sample = tmp_path / "data"
    materialize_offline_smoke_data(sample)
    panel = tmp_path / "panel.parquet"
    stock_frame = pd.read_csv(sample / "prices" / "300001.SZ.csv")
    benchmark_paths = [sample / "prices" / f"{code}.csv" for code in ("399006.SZ", "399006.SH")]
    build_offline_smoke_panel(sample, panel)
    for path in benchmark_paths:
        stock_frame.to_csv(path, index=False)
    root = tmp_path / "library"
    source = Path(__file__).resolve().parents[2] / "strategy_library" / "builtin" / "offline_smoke.py"
    for name in names:
        directory = root / name
        directory.mkdir(parents=True)
        shutil.copyfile(source, directory / "strategy.py")
        (directory / "config.ini").write_text(
            "[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20250102\nend_time = 20250331\noffset_days = 0\n[panel]\ndaily_fields =\n",
            encoding="utf-8",
        )
    patch_library(monkeypatch, "LIBRARY_ROOT", root)
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")
    _register_fixture_deployment(root)
    monkeypatch.setenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", str(root / "deployment.json"))
    return sample, panel, root


def test_real_resident_worker_preserves_both_exports_and_reuses_stock_list(tmp_path, monkeypatch):
    sample, panel, root = _offline_library(tmp_path, monkeypatch, names=("alpha", "beta", "reference"))
    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=60))
    settings = WebWorkerSettings(
        workers=1, memory_bytes=512 * 1024**2, parent_reserve_bytes=512 * 1024**2, timeout_sec=60
    )
    lease = owner.enqueue(["alpha", "beta"], settings)
    slot = owner.claim_slot(lease, settings, available_memory_bytes())
    if slot is None:
        lease.cancel()
        pytest.skip("insufficient memory for the measured 512 MiB offline worker plus parent reserve")
    worker = None
    snapshots = []
    results = []
    window = {"start_time": "20250102", "end_time": "20250331"}
    try:
        with offline_smoke_environment(sample, panel_path=panel):
            worker = LibraryWorkerProcess(
                queue_owner=owner, lease=lease, settings=settings, slot=slot, work_dir=tmp_path / "worker"
            )
            for name in ("alpha", "beta"):
                worker.submit(name, None, window)
                deadline = time.monotonic() + 60
                result = None
                while result is None and time.monotonic() < deadline:
                    try:
                        result = worker.poll(60)
                    except Exception:
                        pytest.fail((tmp_path / "worker" / "worker.log").read_text(encoding="utf-8", errors="replace"))
                    if result is None:
                        time.sleep(0.1)
                assert result is not None, (tmp_path / "worker" / "worker.log").read_text(
                    encoding="utf-8", errors="replace"
                )
                assert result["status"] == "completed", result
                assert result["worker"]["memory"]["limit_bytes"] == settings.memory_bytes
                assert result["worker"]["memory"]["process_peak_rss_bytes"] <= settings.memory_bytes
                assert result["worker"]["memory"]["process_peak_private_commit_bytes"] <= settings.memory_bytes
                results.append(result)
                snapshot = resolve_current_web_cache(root / name)
                assert snapshot is not None
                snapshots.append(snapshot)
                meta = json.loads((snapshot.cache_dir / "meta.json").read_text(encoding="utf-8"))
                run_dir = (Path(__file__).resolve().parents[2] / "web") / "data" / meta["run_id"]
                assert (run_dir / "net_value.json").is_file()
                assert (run_dir / "trades.json").is_file()
                assert sorted((root / name / "net_value_unique_date").glob("*.csv"))
                # The first run-data layer and the immutable library layer
                # describe the very same financial result.
                assert json.loads((run_dir / "net_value.json").read_text(encoding="utf-8")) == json.loads(
                    (snapshot.cache_dir / "net_value.json").read_text(encoding="utf-8")
                )
                lease.append_result(result)
            assert results[0]["worker"]["pid"] == results[1]["worker"]["pid"]
            assert results[1]["worker"]["stock_basic_cache"]["source_reads"] == 1
            assert results[1]["worker"]["stock_basic_cache"]["cache_hits"] >= 1
            with task_lease_scope(lease):
                reference = library._run_single("reference", preflight_window=window)
            assert reference["status"] == "completed", reference
            snapshot = resolve_current_web_cache(root / "reference")
            assert snapshot is not None
            snapshots.append(snapshot)
            for filename in (
                "net_value.json",
                "trades.json",
                "daily_holdings.json",
                "positions.json",
                "position_changes.json",
            ):
                paths = [snapshot.cache_dir / filename for snapshot in snapshots]
                if any(path.exists() for path in paths):
                    assert all(path.exists() for path in paths)
                    baseline = json.loads(paths[-1].read_text(encoding="utf-8"))
                    assert all(json.loads(path.read_text(encoding="utf-8")) == baseline for path in paths[:-1])
            (tmp_path / "reuse_evidence.json").write_text(
                json.dumps(
                    {
                        "case": "offline_fixture_only",
                        "results": results,
                        "reference": reference,
                        "financial_artifacts_exact": True,
                    },
                    indent=2,
                    ensure_ascii=True,
                ),
                encoding="utf-8",
            )
    finally:
        if worker is not None:
            worker.close(force=True)
        owner.release_slot(slot)
        lease.finish()


def test_real_recycled_workers_release_before_readmission_and_preserve_exports(tmp_path, monkeypatch):
    import psutil

    names = ("alpha", "beta", "gamma")
    sample, panel, root = _offline_library(tmp_path, monkeypatch, names=(*names, "reference"))
    marker = tmp_path / "descendant.pid"
    source_path = root / "alpha" / "strategy.py"
    spawning = (
        "import subprocess\nimport sys\nfrom pathlib import Path\n"
        "_child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
        f"Path({str(marker)!r}).write_text(str(_child.pid), encoding='utf-8')\n"
    )
    source_path.write_text(
        source_path.read_text(encoding="utf-8").replace("import numpy as np", spawning + "\nimport numpy as np", 1),
        encoding="utf-8",
    )
    _register_fixture_deployment(root)
    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=60))
    settings = WebWorkerSettings(
        workers=1, memory_bytes=512 * 1024**2, parent_reserve_bytes=512 * 1024**2, timeout_sec=60, max_jobs_per_worker=1
    )
    available = available_memory_bytes()
    if available is None or available < settings.memory_bytes + settings.parent_reserve_bytes:
        pytest.skip("insufficient memory for the protected offline worker plus parent reserve")
    created = []

    def factory(**kwargs):
        assert all(worker.process.poll() is not None for worker in created)
        if created:
            try:
                descendant = psutil.Process(int(marker.read_text(encoding="utf-8")))
                assert not descendant.is_running() or descendant.status() == psutil.STATUS_ZOMBIE
            except psutil.NoSuchProcess:
                pass
        worker = LibraryWorkerProcess(**kwargs)
        created.append(worker)
        return worker

    lease = owner.enqueue(list(names), settings)
    window = {"start_time": "20250102", "end_time": "20250331"}
    try:
        with offline_smoke_environment(sample, panel_path=panel):
            run_queued_library_task(
                owner=owner,
                lease=lease,
                names=list(names),
                dates={},
                windows=dict.fromkeys(names, window),
                settings=settings,
                worker_factory=factory,
            )
            progress = owner.get(lease.task_id)
            assert progress["status"] == "completed", json.dumps(progress)
            assert [result["name"] for result in progress["results"]] == list(names)
            assert len({result["worker"]["pid"] for result in progress["results"]}) == len(names)
            assert all(worker.process.poll() is not None for worker in created)
            assert owner.slot_count() == 0
            reference_lease = owner.enqueue(["reference"], settings)
            try:
                with task_lease_scope(reference_lease):
                    reference = library._run_single("reference", preflight_window=window)
                assert reference["status"] == "completed", reference
            finally:
                reference_lease.finish()
            snapshots = [resolve_current_web_cache(root / name) for name in (*names, "reference")]
            assert all(snapshot is not None for snapshot in snapshots)
            for filename in (
                "net_value.json",
                "trades.json",
                "daily_holdings.json",
                "positions.json",
                "position_changes.json",
            ):
                paths = [snapshot.cache_dir / filename for snapshot in snapshots]
                if any(path.exists() for path in paths):
                    assert all(path.exists() for path in paths)
                    baseline = json.loads(paths[-1].read_text(encoding="utf-8"))
                    assert all(json.loads(path.read_text(encoding="utf-8")) == baseline for path in paths[:-1])
    finally:
        for worker in created:
            worker.close(force=True)
            owner.release_slot(worker.slot)
        if owner.get(lease.task_id)["running"]:
            lease.cancel()


@pytest.mark.parametrize("termination", ["expired", "cancelled"])
def test_worker_reaps_own_tree_without_parent_polling(tmp_path, monkeypatch, termination):
    import psutil

    sample, panel, root = _offline_library(tmp_path, monkeypatch, names=("blocked",))
    marker = tmp_path / "descendant.pid"
    source_path = root / "blocked" / "strategy.py"
    blocking = (
        "import subprocess\nimport sys\nimport time\nfrom pathlib import Path\n"
        "_child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
        f"Path({str(marker)!r}).write_text(str(_child.pid), encoding='utf-8')\n"
        "time.sleep(120)\n"
    )
    source_path.write_text(
        source_path.read_text(encoding="utf-8").replace("import numpy as np", blocking + "\nimport numpy as np", 1),
        encoding="utf-8",
    )
    _register_fixture_deployment(root)
    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=60))
    settings = WebWorkerSettings(workers=1, memory_bytes=512 * 1024**2, parent_reserve_bytes=512 * 1024**2)
    lease = owner.enqueue(["blocked"], settings)
    slot = owner.claim_slot(lease, settings, available_memory_bytes())
    if slot is None:
        lease.cancel()
        pytest.skip("insufficient memory for the protected offline worker plus parent reserve")
    worker = None
    descendant = None
    try:
        with offline_smoke_environment(sample, panel_path=panel):
            worker = LibraryWorkerProcess(
                queue_owner=owner, lease=lease, settings=settings, slot=slot, work_dir=tmp_path / "worker"
            )
            worker.submit("blocked", None, {"start_time": "20250102", "end_time": "20250331"})
            deadline = time.monotonic() + 30
            while not marker.exists() and worker.process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.1)
            assert marker.exists(), (worker.work_dir / "worker.log").read_text(encoding="utf-8", errors="replace")
            descendant = psutil.Process(int(marker.read_text(encoding="utf-8")))
            lease.stop_heartbeat()
            if termination == "expired":
                with owner.store._connect() as connection:
                    row = connection.execute(
                        "SELECT * FROM web_task_state WHERE task_id = ?", (lease.task_id,)
                    ).fetchone()
                    payload = owner.store._row_payload(row)
                    payload["updated_at"] = time.time() - 120
                    connection.execute(
                        "UPDATE web_task_state SET updated_at = ?, payload_json = ? WHERE task_id = ?",
                        (payload["updated_at"], json.dumps(payload), lease.task_id),
                    )
            else:
                owner.request_cancel(lease.task_id)
            # Never call worker.poll or run the parent queue: only the child's
            # read-only watchdog can stop this blocked strategy and its child.
            worker.process.wait(timeout=10)
            deadline = time.monotonic() + 5
            while (
                descendant.is_running() and descendant.status() != psutil.STATUS_ZOMBIE and time.monotonic() < deadline
            ):
                time.sleep(0.1)
            assert not descendant.is_running() or descendant.status() == psutil.STATUS_ZOMBIE
            if termination == "expired":
                with owner.store._connect() as connection:
                    row = connection.execute(
                        "SELECT * FROM web_task_state WHERE task_id = ?", (lease.task_id,)
                    ).fetchone()
                    assert owner.store._row_payload(row)["running"]
                    assert row["updated_at"] < time.time() - 60
    finally:
        if worker is not None:
            worker.close(force=True)
        owner.release_slot(slot)
        if descendant is not None and descendant.is_running() and descendant.status() != psutil.STATUS_ZOMBIE:
            descendant.kill()
        if owner.get(lease.task_id)["running"]:
            lease.cancel()


@pytest.mark.parametrize("termination", ["cancel", "timeout", "parent_eof"])
def test_real_running_worker_and_descendant_are_reaped(tmp_path, monkeypatch, termination):
    import psutil

    sample, panel, root = _offline_library(tmp_path, monkeypatch, names=("blocked",))
    marker = tmp_path / "descendant.pid"
    source_path = root / "blocked" / "strategy.py"
    source = source_path.read_text(encoding="utf-8")
    blocking = (
        "import subprocess\nimport sys\nimport time\nfrom pathlib import Path\n"
        "_child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
        f"Path({str(marker)!r}).write_text(str(_child.pid), encoding='utf-8')\n"
        "time.sleep(120)\n"
    )
    source_path.write_text(source.replace("import numpy as np", blocking + "\nimport numpy as np", 1), encoding="utf-8")
    _register_fixture_deployment(root)
    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=60))
    settings = WebWorkerSettings(
        workers=1, memory_bytes=512 * 1024**2, parent_reserve_bytes=512 * 1024**2, timeout_sec=15
    )
    available = available_memory_bytes()
    if available is None or available < settings.memory_bytes + settings.parent_reserve_bytes:
        pytest.skip("insufficient memory for the measured offline process tree plus parent reserve")
    lease = owner.enqueue(["blocked"], settings)
    created = []

    def factory(**kwargs):
        worker = LibraryWorkerProcess(**kwargs)
        created.append(worker)
        return worker

    thread = threading.Thread(
        target=run_queued_library_task,
        kwargs={
            "owner": owner,
            "lease": lease,
            "names": ["blocked"],
            "dates": {},
            "windows": {"blocked": {"start_time": "20250102", "end_time": "20250331"}},
            "settings": settings,
            "worker_factory": factory,
        },
    )
    descendant = None
    try:
        with offline_smoke_environment(sample, panel_path=panel):
            thread.start()
            deadline = time.monotonic() + 30
            while not marker.exists() and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.1)
            logs = "\n".join(
                (worker.work_dir / "worker.log").read_text(encoding="utf-8", errors="replace")
                for worker in created
                if (worker.work_dir / "worker.log").exists()
            )
            assert marker.exists(), logs or owner.get(lease.task_id)
            descendant = psutil.Process(int(marker.read_text(encoding="utf-8")))
            maintenance = SharedProgressState(store=owner.store, state_key="maintenance", current_key="current")
            assert maintenance.start_task(total=1) is None
            if termination == "cancel":
                owner.request_cancel(lease.task_id)
            elif termination == "parent_eof":
                created[0].process.stdin.close()
            thread.join(25)
            assert not thread.is_alive()
            assert all(worker.process.poll() is not None for worker in created)
            deadline = time.monotonic() + 5
            while (
                descendant.is_running() and descendant.status() != psutil.STATUS_ZOMBIE and time.monotonic() < deadline
            ):
                time.sleep(0.1)
            assert not descendant.is_running() or descendant.status() == psutil.STATUS_ZOMBIE
            progress = owner.get(lease.task_id)
            assert progress["status"] == ("cancelled" if termination == "cancel" else "failed")
            assert owner.slot_count() == 0
            next_task = maintenance.start_task(total=1)
            assert next_task is not None
            next_task.finish()
    finally:
        owner.request_cancel(lease.task_id)
        for worker in created:
            worker.close(force=True)
        if thread.ident is not None:
            thread.join(10)
        if descendant is not None and descendant.is_running():
            try:
                descendant.kill()
                descendant.wait(5)
            except psutil.NoSuchProcess:
                pass
        if owner.get(lease.task_id)["running"]:
            lease.cancel()


def test_real_requests_run_concurrently_with_isolated_results(tmp_path, monkeypatch):
    sample, panel, root = _offline_library(tmp_path, monkeypatch)
    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=60))
    settings = WebWorkerSettings(
        workers=2, memory_bytes=512 * 1024**2, parent_reserve_bytes=512 * 1024**2, timeout_sec=45
    )
    available = available_memory_bytes()
    # Include headroom for fixture imports before the second slot is admitted.
    if available is None or available < 4 * settings.memory_bytes + settings.parent_reserve_bytes:
        pytest.skip("insufficient memory for two protected offline workers and import headroom")
    release = tmp_path / "release"
    markers = [tmp_path / f"{name}.started" for name in ("alpha", "beta")]
    for name, marker in zip(("alpha", "beta"), markers, strict=True):
        path = root / name / "strategy.py"
        barrier = (
            "from pathlib import Path\nimport time\n"
            f"Path({str(marker)!r}).touch()\n"
            f"while not Path({str(release)!r}).exists():\n    time.sleep(0.05)\n"
        )
        path.write_text(
            path.read_text(encoding="utf-8").replace("import numpy as np", barrier + "\nimport numpy as np", 1),
            encoding="utf-8",
        )
    _register_fixture_deployment(root)
    leases = [owner.enqueue([name], settings) for name in ("alpha", "beta")]
    created = []

    def factory(**kwargs):
        worker = LibraryWorkerProcess(**kwargs)
        created.append(worker)
        return worker

    threads = [
        threading.Thread(
            target=run_queued_library_task,
            kwargs={
                "owner": owner,
                "lease": lease,
                "names": [name],
                "dates": {},
                "windows": {name: {"start_time": "20250102", "end_time": "20250331"}},
                "settings": settings,
                "worker_factory": factory,
            },
        )
        for lease, name in zip(leases, ("alpha", "beta"), strict=True)
    ]
    try:
        with offline_smoke_environment(sample, panel_path=panel):
            for thread in threads:
                thread.start()
            deadline = time.monotonic() + 25
            while (
                not all(marker.exists() for marker in markers)
                and all(thread.is_alive() for thread in threads)
                and time.monotonic() < deadline
            ):
                time.sleep(0.1)
            assert all(marker.exists() for marker in markers), [owner.get(lease.task_id) for lease in leases]
            assert owner.slot_count() == 2
            assert len({worker.process.pid for worker in created}) == 2
            assert all(owner.get(lease.task_id)["running"] for lease in leases)
            release.touch()
            for thread in threads:
                thread.join(20)
            assert all(not thread.is_alive() for thread in threads)
            for lease, name in zip(leases, ("alpha", "beta"), strict=True):
                progress = owner.get(lease.task_id)
                assert progress["status"] == "completed", progress
                assert [result["name"] for result in progress["results"]] == [name]
            snapshots = [resolve_current_web_cache(root / name) for name in ("alpha", "beta")]
            assert all(snapshot is not None for snapshot in snapshots)
            for filename in ("net_value.json", "trades.json", "daily_holdings.json"):
                assert json.loads((snapshots[0].cache_dir / filename).read_text(encoding="utf-8")) == json.loads(
                    (snapshots[1].cache_dir / filename).read_text(encoding="utf-8")
                )
            assert owner.slot_count() == 0
    finally:
        for lease in leases:
            owner.request_cancel(lease.task_id)
        for worker in created:
            worker.close(force=True)
        for thread in threads:
            if thread.ident is not None:
                thread.join(10)
        for lease in leases:
            if owner.get(lease.task_id)["running"]:
                lease.cancel()
