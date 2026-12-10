from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest

from web.tasks import memory_admission as admission
from web.tasks.backtest_queue import WebBacktestQueue, WebWorkerSettings
from web.tasks.store import SQLiteTaskStore

pytestmark = pytest.mark.unit
MIB = 1024**2


def _pressure(path: Path, full: float = 0) -> None:
    path.write_text(
        f"some avg10=0.00 avg60=0.00 avg300=0.00 total=0\nfull avg10={full} avg60=0.00 avg300=0.00 total=0\n"
    )


@pytest.fixture
def memory_state(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_BACKTEST_SWAP_BUDGET_MB", "1536")
    monkeypatch.setenv("WEB_BACKTEST_MIN_AVAILABLE_MB", "1024")
    monkeypatch.setenv("WEB_BACKTEST_SWAP_RESERVE_MB", "1024")
    root = tmp_path / "cgroup"
    parent = root / "system.slice"
    worker = parent / "web.service"
    worker.mkdir(parents=True)
    for group in (root, parent, worker):
        (group / "memory.max").write_text("max")
        (group / "memory.swap.max").write_text("max")
        _pressure(group / "memory.pressure")
    (worker / "memory.max").write_text(str(3072 * MIB))
    (worker / "memory.current").write_text(str(128 * MIB))
    (worker / "memory.swap.max").write_text(str(3072 * MIB))
    (worker / "memory.swap.current").write_text(str(64 * MIB))
    membership = tmp_path / "membership"
    membership.write_text("0::/system.slice/web.service\n")
    host_pressure = tmp_path / "pressure"
    _pressure(host_pressure)
    monkeypatch.setattr(admission, "_CGROUP_ROOT", root)
    monkeypatch.setattr(admission, "_SELF_CGROUP_PATH", membership)
    monkeypatch.setattr(admission, "_HOST_PRESSURE_PATH", host_pressure)
    monkeypatch.setattr(admission.sys, "platform", "linux")
    monkeypatch.setattr(psutil, "swap_memory", lambda: SimpleNamespace(free=6144 * MIB))
    return SimpleNamespace(root=root, parent=parent, worker=worker, membership=membership, pressure=host_pressure)


def test_default_admission_uses_only_physical_memory(monkeypatch):
    monkeypatch.delenv("WEB_BACKTEST_SWAP_BUDGET_MB", raising=False)
    monkeypatch.delenv("WEB_BACKTEST_MIN_AVAILABLE_MB", raising=False)
    monkeypatch.delenv("WEB_BACKTEST_SWAP_RESERVE_MB", raising=False)
    monkeypatch.setattr(psutil, "swap_memory", lambda: pytest.fail("default consulted swap"))
    sample = admission.memory_admission(1280 * MIB)
    assert sample.budget_bytes == 1280 * MIB
    assert sample.swap_credit_bytes == 0 and not sample.serial_only
    assert admission.memory_admission(None).budget_bytes is None


def test_credit_admits_existing_budget_without_raising_rss_limits(memory_state, monkeypatch):
    monkeypatch.setenv("WEB_BACKTEST_WORKERS", "4")
    monkeypatch.setenv("WEB_BACKTEST_WORKER_RESERVE_MB", "1664")
    monkeypatch.setenv("WEB_BACKTEST_PARENT_RESERVE_MB", "512")
    sample = admission.memory_admission(1280 * MIB)
    settings = WebWorkerSettings.from_environment()
    assert sample.budget_bytes == 2816 * MIB
    assert sample.swap_credit_bytes == 1536 * MIB
    assert settings.workers == 1
    assert settings.memory_bytes == 1664 * MIB and settings.parent_reserve_bytes == 512 * MIB


@pytest.mark.parametrize("available_mib,expected_budget_mib", [(1023, 0), (1024, 2560)])
def test_physical_start_floor_is_required(memory_state, available_mib, expected_budget_mib):
    sample = admission.memory_admission(available_mib * MIB)
    assert sample.budget_bytes == expected_budget_mib * MIB


@pytest.mark.parametrize("swap_free_mib,expected_credit_mib", [(1023, 0), (1024, 0), (1280, 256), (8192, 1536)])
def test_host_swap_keeps_uncredited_reserve(memory_state, monkeypatch, swap_free_mib, expected_credit_mib):
    monkeypatch.setattr(psutil, "swap_memory", lambda: SimpleNamespace(free=swap_free_mib * MIB))
    assert admission.memory_admission(1280 * MIB).swap_credit_bytes == expected_credit_mib * MIB


@pytest.mark.parametrize("group_name", ["root", "parent", "worker"])
def test_every_cgroup_swap_limit_and_existing_usage_bounds_credit(memory_state, group_name):
    group = getattr(memory_state, group_name)
    (group / "memory.swap.max").write_text(str(2048 * MIB))
    (group / "memory.swap.current").write_text(str(768 * MIB))
    sample = admission.memory_admission(1280 * MIB)
    assert sample.swap_credit_bytes == 256 * MIB
    assert sample.budget_bytes < (1664 + 512) * MIB


@pytest.mark.parametrize("group_name", ["root", "parent", "worker"])
def test_cgroup_memory_headroom_also_enforces_physical_floor(memory_state, group_name):
    group = getattr(memory_state, group_name)
    (group / "memory.max").write_text(str(2048 * MIB))
    (group / "memory.current").write_text(str(1280 * MIB))
    assert admission.memory_admission(1280 * MIB).budget_bytes == 0


@pytest.mark.parametrize("group_name", ["host", "root", "parent", "worker"])
def test_high_memory_pressure_blocks_new_workers(memory_state, group_name):
    pressure = memory_state.pressure if group_name == "host" else getattr(memory_state, group_name) / "memory.pressure"
    _pressure(pressure, full=10)
    assert admission.memory_admission(1280 * MIB).budget_bytes == 0


@pytest.mark.parametrize(
    "failure",
    [
        "unknown_ram",
        "unknown_swap",
        "invalid_swap",
        "missing_pressure",
        "invalid_pressure",
        "missing_limit",
        "negative_limit",
        "v1",
        "relative",
        "escape",
    ],
)
def test_unreadable_safeguards_fail_closed(memory_state, monkeypatch, failure):
    available = 1280 * MIB
    if failure == "unknown_ram":
        available = None
    elif failure == "unknown_swap":
        monkeypatch.setattr(psutil, "swap_memory", lambda: (_ for _ in ()).throw(OSError("unreadable")))
    elif failure == "invalid_swap":
        monkeypatch.setattr(psutil, "swap_memory", lambda: SimpleNamespace(free=None))
    elif failure == "missing_pressure":
        memory_state.pressure.unlink()
    elif failure == "invalid_pressure":
        _pressure(memory_state.pressure, full=float("nan"))
    elif failure == "missing_limit":
        (memory_state.worker / "memory.swap.max").unlink()
    elif failure == "negative_limit":
        (memory_state.worker / "memory.swap.max").write_text("-1")
    elif failure == "v1":
        memory_state.membership.write_text("5:memory:/web.service\n")
    elif failure == "relative":
        memory_state.membership.write_text("0::system.slice/web.service\n")
    else:
        memory_state.membership.write_text("0::/../../other\n")
    sample = admission.memory_admission(available)
    assert sample.budget_bytes in (None, 0) and sample.swap_credit_bytes == 0


def test_host_root_without_limit_files_is_supported(memory_state):
    (memory_state.root / "memory.max").unlink()
    (memory_state.root / "memory.swap.max").unlink()
    assert admission.memory_admission(1280 * MIB).swap_credit_bytes == 1536 * MIB


def test_swap_credit_is_unavailable_on_other_platforms(memory_state, monkeypatch):
    monkeypatch.setattr(admission.sys, "platform", "win32")
    assert admission.memory_admission(1280 * MIB).budget_bytes == 0


@pytest.mark.parametrize(
    "name,value",
    [
        ("WEB_BACKTEST_SWAP_BUDGET_MB", "-1"),
        ("WEB_BACKTEST_SWAP_BUDGET_MB", "nan"),
        ("WEB_BACKTEST_MIN_AVAILABLE_MB", "511"),
        ("WEB_BACKTEST_SWAP_RESERVE_MB", "511"),
    ],
)
def test_invalid_configuration_is_rejected(memory_state, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        admission.memory_admission(1280 * MIB)


def test_swap_mode_has_one_global_queue_slot_even_for_manual_settings(memory_state, tmp_path):
    owner = WebBacktestQueue(SQLiteTaskStore(tmp_path / "tasks.sqlite3", lease_timeout_sec=30))
    settings = WebWorkerSettings(workers=4, memory_bytes=1664 * MIB, parent_reserve_bytes=512 * MIB)
    first = owner.enqueue(["alpha"], settings)
    second = owner.enqueue(["beta"], settings)
    slot = None
    try:
        slot = owner.claim_slot(first, settings, 1280 * MIB)
        assert slot is not None
        assert owner.claim_slot(second, settings, 8192 * MIB) is None
        owner.release_slot(slot)
        first.finish()
        slot = owner.claim_slot(second, settings, 1280 * MIB)
        assert slot is not None
    finally:
        if slot is not None:
            owner.release_slot(slot)
        for lease in (first, second):
            if owner.get(lease.task_id)["running"]:
                lease.cancel()


def test_project_memory_wait_uses_bounded_credit_and_recovers_after_pressure(memory_state, monkeypatch):
    from web.domains.codex import service as codex_service

    updates = []
    lease = SimpleNamespace(update_metadata=lambda **data: updates.append(data), set_current=updates.append)
    monkeypatch.setattr(codex_service, "available_memory_bytes", lambda: 1280 * MIB)
    _pressure(memory_state.pressure, full=10)
    monkeypatch.setattr(codex_service.time, "sleep", lambda _: _pressure(memory_state.pressure))
    codex_service._wait_for_memory(
        lease, (1664 + 512) * MIB, WebWorkerSettings(), checkpoint=lambda: None, wait_until_available=True
    )
    assert {"status": "waiting_memory"} in updates
    assert any(isinstance(update, str) and "swap 准入额度 0 MiB" in update for update in updates)
