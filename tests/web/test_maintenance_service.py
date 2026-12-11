from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import web.operations.common as maintenance_common
import web.operations.data as maintenance_data
import web.operations.repository as repository_update
from web.operations.common import MaintenanceRequestError
from web.tasks.progress import create_web_progress_state


@pytest.fixture(autouse=True)
def _isolate_progress(tmp_path, monkeypatch):
    state = create_web_progress_state(
        state_key="maintenance",
        current_key="current",
        include_error=True,
        environ={"WEB_TASK_STATE_DB": str(tmp_path / "maintenance.sqlite3")},
    )
    monkeypatch.setattr(maintenance_common, "MAINTENANCE_PROGRESS", state)
    monkeypatch.setattr(repository_update, "MAINTENANCE_PROGRESS", state)


def _materialize_update_scripts(root: Path) -> None:
    tools_dir = root / "tools"
    tools_dir.mkdir(parents=True)
    (tools_dir / "update_panel_online.py").write_text("", encoding="utf-8")


@pytest.mark.parametrize("kind", ["data_update", "version_update"])
def test_worker_start_failure_releases_the_maintenance_lease(tmp_path, monkeypatch, kind):
    def fail_thread(**kwargs):
        raise OSError("maintenance thread unavailable")

    if kind == "data_update":
        _materialize_update_scripts(tmp_path)
        monkeypatch.setattr(maintenance_data, "PROJECT_ROOT", tmp_path)
        monkeypatch.setattr(maintenance_data, "threading", SimpleNamespace(Thread=fail_thread))

        def start():
            return maintenance_data.start_data_update({})

    else:
        monkeypatch.setattr(repository_update, "threading", SimpleNamespace(Thread=fail_thread))
        monkeypatch.setattr(
            repository_update, "_validate_version_preflight", lambda: {"update_branch": "main", "revision": "test"}
        )
        start = repository_update.start_version_update

    with pytest.raises(OSError, match="maintenance thread unavailable"):
        start()
    progress = maintenance_common.get_maintenance_progress()
    assert progress["cancelled"] is True
    assert progress["error"] == "worker_start_failed"
    next_lease = maintenance_common.start_maintenance_task(total=0)
    assert next_lease is not None
    next_lease.finish()


def test_build_data_update_tasks_uses_tushare_panel_builder(tmp_path, monkeypatch):
    _materialize_update_scripts(tmp_path)
    monkeypatch.setattr(maintenance_data, "PROJECT_ROOT", tmp_path)

    tasks = maintenance_data.build_data_update_tasks({"max_workers": 4})

    assert [task.kind for task in tasks] == ["rebuild_panel"]
    assert tasks[0].label == "更新 Panel"
    assert "--quiet" not in tasks[0].command
    assert tasks[0].command[tasks[0].command.index("--mode") + 1] == "auto"
    assert tasks[0].command[1].endswith("update_panel_online.py")
    assert "--verify" in tasks[0].command
    assert tasks[0].command[tasks[0].command.index("--workers") + 1] == "4"
    assert not any("update_data.py" in part or "--db" == part for part in tasks[0].command)


def test_market_date_reads_configured_panel_and_refreshes_after_publication(tmp_path, monkeypatch):
    import config

    panel = tmp_path / "custom.parquet"
    panel.write_bytes(b"panel")
    manifest = panel.with_suffix(".manifest.json")
    monkeypatch.setattr(config, "get_config", lambda: SimpleNamespace(panel=SimpleNamespace(path=str(panel))))
    assert maintenance_common.get_maintenance_progress()["latest_trade_date"] is None
    manifest.write_text(json.dumps({"max_trade_date": "20261012"}), encoding="utf-8")
    assert maintenance_common.get_maintenance_progress()["latest_trade_date"] == "2026-10-12"
    manifest.write_text(json.dumps({"max_trade_date": "2026-10-13"}), encoding="utf-8")
    assert maintenance_common.get_maintenance_progress()["latest_trade_date"] == "2026-10-13"
    manifest.write_text(json.dumps({"max_trade_date": "20261399"}), encoding="utf-8")
    assert maintenance_common.get_maintenance_progress()["latest_trade_date"] is None
    manifest.write_text("invalid json", encoding="utf-8")
    assert maintenance_common.get_maintenance_progress()["latest_trade_date"] is None
    panel.unlink()
    assert maintenance_common.get_maintenance_progress()["latest_trade_date"] is None


def _write_anomalies(tmp_path, monkeypatch, *, count=25, status="completed", bind_paths=True):
    summary, data = tmp_path / "panel.anomalies.json", tmp_path / "panel.anomalies.csv"
    if bind_paths:
        monkeypatch.setattr(maintenance_common, "_data_anomaly_paths", lambda: (summary, data))
    summary.write_text(
        json.dumps({"report_id": "run-1", "count": count, "status": status, "updated_at": "2026-11-10T02:00:00Z"})
    )
    with data.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["stock_code", "trade_date", "open", "high", "low", "close", "volume_lots", "issue"]
        )
        writer.writeheader()
        for code in range(count):
            writer.writerow(
                {
                    "stock_code": f"{code:06d}.SZ",
                    "trade_date": "1991-11-07",
                    "open": 15.5,
                    "high": 18.3,
                    "low": 17.5,
                    "close": 17.7,
                    "volume_lots": 1044,
                    "issue": "开盘或收盘价超出高低价范围",
                }
            )
    return summary, data


def test_anomalies_are_persistent_and_page_without_loading_the_price_panel(tmp_path, monkeypatch):
    summary, data = _write_anomalies(tmp_path, monkeypatch)
    assert maintenance_common.MAINTENANCE_PROGRESS.is_running() is False
    progress = maintenance_common.get_maintenance_progress()
    assert progress["data_anomalies"]["count"] == 25
    first = maintenance_common.get_data_anomalies(limit=20)
    second = maintenance_common.get_data_anomalies(offset=20, limit=20)
    assert len(first["items"]) == 20 and len(second["items"]) == 5
    assert second["items"][0]["stock_code"] == "000020.SZ"
    assert second["items"][0]["open"] == 15.5 and second["items"][0]["low"] == 17.5
    lease = maintenance_common.start_maintenance_task(total=0)
    assert lease is not None
    lease.finish()
    assert maintenance_common.get_maintenance_progress()["data_anomalies"]["count"] == 25


def test_anomaly_report_is_visible_before_a_full_panel_has_been_published(tmp_path, monkeypatch):
    import config

    _write_anomalies(tmp_path, monkeypatch, count=1, status="running", bind_paths=False)
    monkeypatch.setattr(
        config, "get_config", lambda: SimpleNamespace(panel=SimpleNamespace(path=str(tmp_path / "panel.parquet")))
    )
    monkeypatch.delenv("PRICE_PANEL_PATH", raising=False)
    assert not (tmp_path / "panel.parquet").exists()
    assert maintenance_common.get_maintenance_progress()["data_anomalies"]["count"] == 1


@pytest.mark.parametrize("offset,limit", [(-1, 20), (0, 0), (0, 101), ("bad", 20)])
def test_anomaly_pagination_rejects_invalid_ranges(offset, limit):
    with pytest.raises(MaintenanceRequestError):
        maintenance_common.get_data_anomalies(offset=offset, limit=limit)


def test_bad_anomaly_metadata_does_not_break_other_maintenance_controls(tmp_path, monkeypatch):
    summary, data = _write_anomalies(tmp_path, monkeypatch)
    summary.write_text("invalid-json")
    progress = maintenance_common.get_maintenance_progress()
    assert progress["data_anomalies"]["error"] == "异常行情报告无法读取"
    with pytest.raises(MaintenanceRequestError, match="异常行情报告无法读取"):
        maintenance_common.get_data_anomalies()


def test_anomaly_detail_endpoint_requires_admin_authorization(tmp_path, monkeypatch):
    from flask import Flask

    from web.http.admin import admin_api

    _write_anomalies(tmp_path, monkeypatch, count=1)
    monkeypatch.setenv("WEB_ADMIN_TOKEN", "test-anomaly-token")
    app = Flask(__name__)
    app.register_blueprint(admin_api)
    client = app.test_client()
    assert client.get("/api/admin/data-anomalies").status_code == 401
    response = client.get(
        "/api/admin/data-anomalies?offset=0&limit=20", headers={"X-Web-Admin-Token": "test-anomaly-token"}
    )
    assert response.status_code == 200 and response.json["items"][0]["trade_date"] == "1991-11-07"


def test_data_update_targets_configured_panel(tmp_path, monkeypatch):
    _materialize_update_scripts(tmp_path)
    monkeypatch.setattr(maintenance_data, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(
        maintenance_data,
        "get_config",
        lambda: SimpleNamespace(panel=SimpleNamespace(path="custom.parquet"), repo_root=tmp_path),
    )
    task = maintenance_data.build_data_update_tasks({})[0]
    assert task.command[task.command.index("--output") + 1] == str(tmp_path / "custom.parquet")


def test_data_update_does_not_write_into_frozen_snapshot_directory(tmp_path, monkeypatch):
    _materialize_update_scripts(tmp_path)
    monkeypatch.setattr(maintenance_data, "PROJECT_ROOT", tmp_path)
    snapshot = tmp_path / "snapshots"
    snapshot.mkdir()
    monkeypatch.setattr(
        maintenance_data, "get_config", lambda: SimpleNamespace(panel=SimpleNamespace(path=str(snapshot)))
    )
    with pytest.raises(MaintenanceRequestError, match="不能直接更新快照目录"):
        maintenance_data.build_data_update_tasks({})


def test_command_publishes_progress_before_child_finishes(tmp_path):
    progress_path = tmp_path / "progress.json"
    acknowledgement = tmp_path / "observed"
    script = tmp_path / "worker.py"
    script.write_text(
        "import json, sys, time\n"
        "from pathlib import Path\n"
        "Path(sys.argv[1]).write_text(json.dumps({'completed': 2, 'total': 4}))\n"
        "print('download 2/4 trade dates', flush=True)\n"
        "deadline = time.monotonic() + 5\n"
        "while not Path(sys.argv[2]).exists():\n"
        "    if time.monotonic() > deadline: sys.exit(1)\n"
        "    time.sleep(0.01)\n"
        "print('update done')\n",
        encoding="utf-8",
    )
    observed = []

    def on_tick():
        if progress_path.exists():
            observed.append(json.loads(progress_path.read_text(encoding="utf-8")))

    live_output = []

    def on_output(stdout, stderr):
        live_output.append((stdout, stderr))
        if "download 2/4 trade dates" in stdout:
            acknowledgement.touch()

    task = maintenance_common.MaintenanceTask(
        "panel", "更新 Panel", (sys.executable, str(script), str(progress_path), str(acknowledgement))
    )
    result = maintenance_common.run_command(task, timeout=10, on_tick=on_tick, on_output=on_output)
    assert observed[0] == {"completed": 2, "total": 4}
    assert result["status"] == "completed"
    assert "update done" in result["stdout_tail"]
    assert any("download 2/4 trade dates" in stdout and "update done" not in stdout for stdout, _ in live_output)
    assert "update done" in live_output[-1][0]


def test_command_bounds_live_output_and_preserves_child_append(tmp_path):
    acknowledgement = tmp_path / "observed"
    script = tmp_path / "worker.py"
    script.write_text(
        "import sys, time\n"
        "from pathlib import Path\n"
        "print('行情' * 5000, flush=True)\n"
        "print('first output', flush=True)\n"
        "deadline = time.monotonic() + 5\n"
        "while not Path(sys.argv[1]).exists():\n"
        "    if time.monotonic() > deadline: sys.exit(1)\n"
        "    time.sleep(0.01)\n"
        "print('second output', flush=True)\n"
        "print('error detail', file=sys.stderr, flush=True)\n",
        encoding="utf-8",
    )
    outputs = []

    def on_output(stdout, stderr):
        outputs.append((stdout, stderr))
        assert len(stdout) <= maintenance_common.OUTPUT_TAIL_BYTES
        if "first output" in stdout:
            acknowledgement.touch()

    task = maintenance_common.MaintenanceTask("panel", "Panel", (sys.executable, str(script), str(acknowledgement)))
    result = maintenance_common.run_command(task, timeout=10, on_output=on_output)
    assert result["status"] == "completed"
    assert result["stdout_tail"].splitlines()[-2:] == ["first output", "second output"]
    assert outputs[-1][0] == result["stdout_tail"]
    assert outputs[-1][1].splitlines() == ["error detail"]


def test_command_timeout_preserves_diagnostics():
    task = maintenance_common.MaintenanceTask(
        "panel", "更新 Panel", (sys.executable, "-c", "import time; time.sleep(10)")
    )
    result = maintenance_common.run_command(task, timeout=0.1)
    assert result["status"] == "failed"
    assert result["return_code"] is None
    assert "命令执行超时" in result["stderr_tail"]


@pytest.mark.parametrize("status", ["completed", "failed"])
def test_data_worker_publishes_live_progress_and_keeps_command_result(tmp_path, monkeypatch, status):
    _materialize_update_scripts(tmp_path)
    monkeypatch.setattr(maintenance_data, "PROJECT_ROOT", tmp_path)

    class ImmediateThread:
        def __init__(self, *, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    def run(task, *, idle_timeout, activity, on_tick, on_output):
        assert idle_timeout > 0
        progress_path = Path(task.command[task.command.index("--progress-json") + 1])
        progress_path.write_text("{", encoding="utf-8")
        on_tick()
        assert activity() is None
        progress_path.write_text(
            json.dumps({"stage": "downloading", "completed": 2, "total": 4, "unit": "trade_dates"}), encoding="utf-8"
        )
        on_tick()
        assert activity()["completed"] == 2
        on_output("download 2/4 trade dates\n", "retrying\n")
        snapshot = maintenance_common.MAINTENANCE_PROGRESS.snapshot(deep=True)
        assert snapshot["running"] is True
        assert snapshot["completed"] == 0
        assert snapshot["data_progress"]["completed"] == 2
        assert snapshot["data_progress"]["total"] == 4
        assert snapshot["data_log"] == {"stdout": "download 2/4 trade dates\n", "stderr": "retrying\n"}
        return {"task": task.kind, "status": status}

    monkeypatch.setattr(maintenance_data.threading, "Thread", ImmediateThread)
    monkeypatch.setattr(maintenance_data, "run_command", run)
    assert maintenance_data.start_data_update({}) is True
    snapshot = maintenance_common.MAINTENANCE_PROGRESS.snapshot(deep=True)
    assert snapshot["running"] is False
    assert snapshot["failed"] is (status == "failed")
    assert snapshot["results"][0]["status"] == status


def test_build_data_update_tasks_supports_panel_dry_run(tmp_path, monkeypatch):
    _materialize_update_scripts(tmp_path)
    monkeypatch.setattr(maintenance_data, "PROJECT_ROOT", tmp_path)

    tasks = maintenance_data.build_data_update_tasks({"dry_run": True})

    assert [task.kind for task in tasks] == ["rebuild_panel"]
    assert "--dry-run" in tasks[0].command


@pytest.mark.parametrize(
    ("payload", "message"), (({"start_date": "20260701", "end_date": "20260724", "max_workers": 0}, "1 到 32"),)
)
def test_build_data_update_tasks_rejects_invalid_payload(tmp_path, monkeypatch, payload, message):
    _materialize_update_scripts(tmp_path)
    monkeypatch.setattr(maintenance_data, "PROJECT_ROOT", tmp_path)

    with pytest.raises(MaintenanceRequestError, match=message):
        maintenance_data.build_data_update_tasks(payload)


def test_repository_status_reports_github_target_and_redacts_credentials(monkeypatch):
    responses = {
        ("rev-parse", "--is-inside-work-tree"): "true",
        ("symbolic-ref", "--quiet", "--short", "HEAD"): "main",
        ("rev-parse", "HEAD"): "a" * 40,
        ("rev-parse", "--short=12", "HEAD"): "a" * 12,
        ("log", "-1", "--format=%s"): "release",
        ("remote", "get-url", "origin"): "https://user:secret@github.com/acme/repo.git",
        ("status", "--porcelain=v1"): "",
        ("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"): "origin/main",
        ("rev-parse", "refs/remotes/origin/main"): "b" * 40,
        ("rev-list", "--left-right", "--count", "HEAD...refs/remotes/origin/main"): "0\t3",
    }

    def _fake_git_text(*args, required=True):
        del required
        return responses.get(tuple(args), "")

    monkeypatch.setattr(repository_update, "_git_text", _fake_git_text)

    status = repository_update.get_repository_status()

    assert status["available"] is True
    assert status["can_update"] is True
    assert status["update_available"] is True
    assert status["behind"] == 3
    assert status["target_ref"] == "origin/main"
    assert status["remote_url"] == "https://github.com/acme/repo.git"
    assert "secret" not in status["remote_url"]


def test_repository_status_refuses_dirty_worktree(monkeypatch):
    def _fake_git_text(*args, required=True):
        del required
        values = {
            ("rev-parse", "--is-inside-work-tree"): "true",
            ("symbolic-ref", "--quiet", "--short", "HEAD"): "main",
            ("remote", "get-url", "origin"): "git@github.com:acme/repo.git",
            ("status", "--porcelain=v1"): " M web/server.py",
            ("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"): "origin/main",
        }
        return values.get(tuple(args), "")

    monkeypatch.setattr(repository_update, "_git_text", _fake_git_text)

    status = repository_update.get_repository_status()

    assert status["dirty"] is True
    assert status["can_update"] is False
    with pytest.raises(MaintenanceRequestError, match="未提交改动"):
        repository_update._validate_version_preflight()


def test_version_update_fetches_then_fast_forwards(monkeypatch):
    preflight = {
        "available": True,
        "can_update": True,
        "dirty": False,
        "diverged": False,
        "branch": "main",
        "update_branch": "main",
        "revision": "a" * 40,
        "ahead": 0,
        "behind": 2,
    }
    commands: list[tuple[str, ...]] = []

    class _ImmediateThread:
        def __init__(self, *, target, **kwargs):
            del kwargs
            self.target = target

        def start(self):
            self.target()

    def _run(task, *, timeout=None):
        del timeout
        commands.append(task.command)
        return {
            "task": task.kind,
            "label": task.label,
            "status": "completed",
            "return_code": 0,
            "duration_sec": 0.1,
            "stdout_tail": "",
            "stderr_tail": "",
        }

    monkeypatch.setattr(repository_update, "_validate_version_preflight", lambda: dict(preflight))
    monkeypatch.setattr(repository_update, "run_command", _run)
    monkeypatch.setattr(repository_update, "_git_text", lambda *args, **kwargs: "b" * 40)
    monkeypatch.setattr(repository_update, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(maintenance_common, "log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(repository_update.threading, "Thread", _ImmediateThread)

    assert repository_update.start_version_update() is True

    progress = maintenance_common.get_maintenance_progress()
    assert progress["running"] is False
    assert progress["task_kind"] == "version_update"
    assert [result["status"] for result in progress["results"]] == ["completed", "completed"]
    assert commands == [
        ("git", "fetch", "--prune", "origin", "main"),
        ("git", "merge", "--ff-only", "refs/remotes/origin/main"),
    ]
    assert progress["results"][-1]["restart_required"] is True
