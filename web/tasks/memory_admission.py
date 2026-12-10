"""Explicit, bounded swap credit for serial Web workers on Linux."""

from __future__ import annotations

import math
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from web.tasks.worker_memory import available_memory_bytes

_MIB = 1024**2
_CGROUP_ROOT = Path("/sys/fs/cgroup")
_SELF_CGROUP_PATH = Path("/proc/self/cgroup")
_HOST_PRESSURE_PATH = Path("/proc/pressure/memory")
_MAX_FULL_PRESSURE_PERCENT = 10.0


class _HighMemoryPressure(ValueError):
    pass


def _megabytes(name: str, default: int, minimum: int) -> int:
    value = int(os.environ.get(name, str(default)))
    if value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}")
    return value * _MIB


@dataclass(frozen=True)
class MemoryAdmissionSettings:
    swap_budget_bytes: int = 0
    min_available_bytes: int = 1024 * _MIB
    swap_reserve_bytes: int = 1024 * _MIB

    @classmethod
    def from_environment(cls) -> "MemoryAdmissionSettings":
        return cls(
            swap_budget_bytes=_megabytes("WEB_BACKTEST_SWAP_BUDGET_MB", 0, 0),
            min_available_bytes=_megabytes("WEB_BACKTEST_MIN_AVAILABLE_MB", 1024, 512),
            swap_reserve_bytes=_megabytes("WEB_BACKTEST_SWAP_RESERVE_MB", 1024, 512),
        )


@dataclass(frozen=True)
class MemoryAdmission:
    available_bytes: int | None
    swap_credit_bytes: int = 0
    serial_only: bool = False
    reason: str | None = None

    @property
    def budget_bytes(self) -> int | None:
        if self.available_bytes is None:
            return None
        return self.available_bytes + self.swap_credit_bytes


def _full_pressure(path: Path) -> float:
    for line in path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if fields and fields[0] == "full":
            values = dict(field.split("=", 1) for field in fields[1:])
            value = float(values["avg10"])
            if math.isfinite(value) and 0 <= value <= 100:
                return value
    raise ValueError(f"invalid memory pressure sample: {path}")


def _headroom(group: Path, resource: str) -> int | None:
    limit_path = group / f"{resource}.max"
    # A host's root cgroup has no memory.max; a namespaced root may have one.
    if group == _CGROUP_ROOT and not limit_path.exists():
        return None
    raw_limit = limit_path.read_text(encoding="utf-8").strip()
    if raw_limit == "max":
        return None
    limit = int(raw_limit)
    current = int((group / f"{resource}.current").read_text(encoding="utf-8").strip())
    if limit < 0 or current < 0:
        raise ValueError("negative cgroup memory limit or usage")
    return max(0, limit - current)


def _cgroup_headroom(available: int, swap_free: int) -> tuple[int, int]:
    memberships = _SELF_CGROUP_PATH.read_text(encoding="utf-8").splitlines()
    membership = next(line.removeprefix("0::") for line in memberships if line.startswith("0::"))
    if not membership.startswith("/"):
        raise ValueError("cgroup membership must be absolute")
    root = _CGROUP_ROOT.resolve()
    group = (root / membership.lstrip("/")).resolve()
    if not group.is_relative_to(root):
        raise ValueError("cgroup membership escapes its mount")
    while True:
        memory_remaining = _headroom(group, "memory")
        swap_remaining = _headroom(group, "memory.swap")
        if memory_remaining is not None:
            available = min(available, memory_remaining)
        if swap_remaining is not None:
            swap_free = min(swap_free, swap_remaining)
        if _full_pressure(group / "memory.pressure") >= _MAX_FULL_PRESSURE_PERCENT:
            raise _HighMemoryPressure("cgroup memory pressure is high")
        if group == root:
            return available, swap_free
        group = group.parent


def memory_admission(available_bytes: int | None) -> MemoryAdmission:
    """Keep physical-only defaults; fail closed for unreadable swap safeguards.

    Credit never increases an RSS limit. Enabling it restricts the shared queue
    to one worker, retains a physical floor and uncredited swap, and respects
    every ancestor cgroup's remaining memory and swap allowance.
    """
    settings = MemoryAdmissionSettings.from_environment()
    serial = settings.swap_budget_bytes > 0
    if available_bytes is None:
        return MemoryAdmission(None, serial_only=serial, reason="可用物理内存未知")
    available = max(0, int(available_bytes))
    if not serial:
        return MemoryAdmission(available)
    if sys.platform != "linux":
        return MemoryAdmission(0, serial_only=True, reason="swap 准入仅支持 Linux cgroup v2")
    try:
        import psutil

        if _full_pressure(_HOST_PRESSURE_PATH) >= _MAX_FULL_PRESSURE_PERCENT:
            return MemoryAdmission(0, serial_only=True, reason="宿主机换页压力较高")
        swap_free = max(0, int(psutil.swap_memory().free))
        available, swap_free = _cgroup_headroom(available, swap_free)
    except _HighMemoryPressure:
        return MemoryAdmission(0, serial_only=True, reason="服务或父 cgroup 换页压力较高")
    except (OSError, ValueError, TypeError, KeyError, StopIteration, ImportError, AttributeError):
        return MemoryAdmission(0, serial_only=True, reason="swap 或 cgroup 内存保护信息不可用")
    if available < settings.min_available_bytes:
        return MemoryAdmission(0, serial_only=True, reason="可用物理内存低于启动底线")
    credit = min(settings.swap_budget_bytes, max(0, swap_free - settings.swap_reserve_bytes))
    return MemoryAdmission(available, swap_credit_bytes=credit, serial_only=True)


def wait_for_worker_memory(
    lease,
    required_bytes: int,
    activity=None,
    *,
    resource_wait_sec: float,
    checkpoint: Callable[[], None],
    wait_until_available: bool = False,
    measure_available: Callable[[], int | None] = available_memory_bytes,
) -> None:
    deadline = time.monotonic() + resource_wait_sec
    waiting = False
    while True:
        checkpoint()
        available = measure_available()
        admission = memory_admission(available)
        if admission.budget_bytes is not None and admission.budget_bytes >= required_bytes:
            return
        available_text = "未知" if available is None else f"{available // 1024**2} MiB"
        if admission.serial_only:
            available_text += f"，swap 准入额度 {admission.swap_credit_bytes // 1024**2} MiB"
            if admission.reason:
                available_text += f"（{admission.reason}）"
        if not wait_until_available and (available is None or time.monotonic() >= deadline):
            raise MemoryError(
                f"可用内存不足以预留策略 worker 与父进程：需要 {required_bytes // 1024**2} MiB，当前 {available_text}"
            )
        if wait_until_available:
            lease.update_metadata(status="waiting_memory")
        lease.set_current(f"等待可用内存：需要 {required_bytes // 1024**2} MiB，当前 {available_text}")
        if activity is not None and not waiting:
            activity.add("waiting", f"等待可用内存：需要 {required_bytes // 1024**2} MiB，当前 {available_text}")
            waiting = True
        time.sleep(0.2)
