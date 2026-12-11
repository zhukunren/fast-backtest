"""Launch and supervise the bounded worker used by Codex backtests and experiments."""

from __future__ import annotations

import atexit
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from web.domains.codex.execution.isolation_lifecycle import codex_sandbox_ownership
from web.domains.codex.execution.process_resources import ROOT, worker_tree_rss
from web.domains.codex.execution.worker_standby import StandbyWorkerPool
from web.domains.codex.requests.contract import execution_overrides
from web.library.worker_process import terminate_worker_tree
from web.strategies.execution_plan import CodexWorkerSettings
from web.tasks.backtest_queue import WebWorkerSettings, available_memory_bytes

_standby_workers = StandbyWorkerPool()
atexit.register(_standby_workers.close)


def build_backtest_worker_command(source_path: Path, output: Path, request: dict, settings: WebWorkerSettings) -> dict:
    if not isinstance(settings, CodexWorkerSettings):
        raise ValueError("backtest worker requires admitted execution settings")
    plan = settings.execution_plan
    plan.require_request(request)
    args = [
        "backtest",
        "--module",
        str(source_path),
        "--start-time",
        request["start_date"],
        "--end-time",
        request["end_date"],
        "--output-dir",
        str(output),
    ]
    if not plan.isolated:
        args.append("--allow-outside-generated")
    if request.get("panel_debug_stock"):
        args += ["--panel-debug-stock", request["panel_debug_stock"]]
    for key in ("min_return", "max_drawdown", "min_win_rate"):
        if request.get(key) is not None:
            args += ["--" + key.replace("_", "-"), str(request[key])]
    for key, value in execution_overrides(request, execution=plan.execution).items():
        args += ["--override", key + "=" + json.dumps(value, ensure_ascii=True)]
    selected_codes = (
        [request["single_stock_code"]]
        if plan.execution.run_mode == "single"
        else sorted(request.get("target_weights", {}), key=str.casefold)
    )
    command: dict[str, Any] = {"args": args, "selected_stock_codes": selected_codes, "execution_plan": plan.to_dict()}
    if not plan.isolated:
        return command

    inputs = {"source_path": str(source_path), "output": str(output), "request": request}
    if plan.execution.uses_config_weights:
        command["fixed_configuration"] = inputs
        return command

    from strategies.isolation.client import SandboxLimits, container_command

    image = os.environ.get("WEB_CODEX_SANDBOX_IMAGE", "")
    container_command("docker", image, "jshs-strategy-" + "0" * 32, SandboxLimits(memory_bytes=settings.memory_bytes))
    isolated = {
        **inputs,
        "image": image,
        "memory_bytes": settings.memory_bytes,
        "timeout_sec": min(settings.timeout_sec, 600),
        "container_name": "jshs-strategy-" + uuid4().hex,
    }
    if "decision" in plan.session_roles:
        isolated["decision_container_name"] = "jshs-strategy-" + uuid4().hex
    command["isolated"] = isolated
    return command


@contextmanager
def _worker_process(
    log_path: Path, command: dict, *, env: dict[str, str] | None = None
) -> Iterator[subprocess.Popen[bytes]]:
    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "web.domains.codex.execution.backtest_worker"],
            cwd=ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
            text=False,
            creationflags=creationflags,
            start_new_session=sys.platform != "win32",
        )
        try:
            _send_worker_command(process, command)
            yield process
        finally:
            try:
                terminate_worker_tree(process)
            finally:
                if process.stdin is not None:
                    try:
                        process.stdin.close()
                    except OSError:
                        pass


def _send_worker_command(process: subprocess.Popen[bytes], command: dict) -> None:
    if process.stdin is None:
        raise RuntimeError("Codex worker pipe unavailable")
    process.stdin.write((json.dumps(command) + "\n").encode("utf-8"))
    process.stdin.flush()


def _backtest_environment() -> dict[str, str]:
    from web.domains.codex.execution.process_environment import backtest_process_environment

    env = backtest_process_environment()
    for key in (
        "KERNEL_THREADS",
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "NUMBA_NUM_THREADS",
        "OUTER_WORKERS",
        "CODEX_BACKTEST_MEMORY_DIAGNOSTICS",
    ):
        env[key] = "1"
    return env


def _standby_enabled() -> bool:
    return os.environ.get("WEB_CODEX_BACKTEST_STANDBY") == "1"


def prime_backtest_standby() -> None:
    if _standby_enabled():
        settings = WebWorkerSettings.from_environment()
        _standby_workers.prime(_backtest_environment(), parent_reserve_bytes=settings.parent_reserve_bytes)


@contextmanager
def _backtest_process(
    log_path: Path, command: dict, settings: CodexWorkerSettings
) -> Iterator[tuple[subprocess.Popen[bytes], str]]:
    env = _backtest_environment()
    use_standby = _standby_enabled() and settings.execution_plan.isolated
    worker = _standby_workers.take(env, memory_bytes=settings.memory_bytes) if use_standby else None
    try:
        if worker is None:
            with _worker_process(log_path, command, env=env) as process:
                yield process, "cold"
        else:
            with log_path.open("wb") as log:
                try:
                    worker.forward_to(log)
                    process = worker.process
                    _send_worker_command(process, command)
                    yield process, "standby"
                finally:
                    worker.close()
    finally:
        if worker is not None:
            worker.close()
        if use_standby:
            _standby_workers.prime(env, parent_reserve_bytes=settings.parent_reserve_bytes)


def _sample_location(stage_path: Path, last_stage: str) -> str:
    try:
        stage = json.loads(stage_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return last_stage
    if not isinstance(stage, dict):
        return last_stage
    return str(stage.get("stage", last_stage))[:300]


def _monitor_backtest(
    process: subprocess.Popen[bytes],
    stage_path: Path,
    settings: WebWorkerSettings,
    usage: dict,
    *,
    checkpoint: Callable[[], None],
) -> str | None:
    deadline = time.monotonic() + settings.timeout_sec
    while process.poll() is None:
        checkpoint()
        if time.monotonic() > deadline:
            raise TimeoutError("本轮回测超时")
        rss = worker_tree_rss(process)
        if rss is None:
            break
        location = _sample_location(stage_path, usage["last_stage"])
        usage["last_stage"] = location
        peaks = usage["stage_peak_rss_bytes"]
        if location in peaks or len(peaks) < 64:
            peaks[location] = max(peaks.get(location, 0), rss)
        if rss > usage["peak_rss_bytes"]:
            usage["peak_rss_bytes"] = rss
            usage["peak_stage"] = location
            usage["available_bytes_at_peak"] = available_memory_bytes()
        if rss > settings.memory_bytes:
            return location
        time.sleep(usage["sample_interval_sec"])
    return None


def _memory_limit_summary(usage: dict, limit: int, location: str) -> dict:
    return {
        "ok": False,
        "status": "resource_limit",
        "failure_code": "backtest_memory_limit",
        "failure_stage": location,
        "reason": (
            f"本轮回测超出内存限制：进程树 RSS 峰值 {usage['peak_rss_bytes'] / 1024**2:.1f} MiB，"
            f"预算 {limit / 1024**2:.0f} MiB；采样阶段 {location}。"
            "请减少数据复制、重复排序和无用中间列，保持固定日期、股票池和金融规则后重试。"
        ),
        "resource_usage": usage,
    }


def run_backtest_worker(
    source_path: Path,
    output: Path,
    request: dict,
    lease,
    settings: CodexWorkerSettings,
    *,
    checkpoint: Callable[[], None],
) -> dict:
    command = build_backtest_worker_command(source_path, output, request, settings)
    isolated = command.get("isolated", {})
    names = [isolated[key] for key in ("container_name", "decision_container_name") if key in isolated]
    output.mkdir(parents=True, exist_ok=True)
    stage_path = output / "memory_stage.json"
    stage_path.unlink(missing_ok=True)
    usage = {
        "scope": "backtest_process_tree_rss",
        "limit_bytes": settings.memory_bytes,
        "peak_rss_bytes": 0,
        "sample_interval_sec": 0.2,
        "last_stage": "worker_startup",
        "stage_peak_rss_bytes": {},
    }
    with codex_sandbox_ownership(lease, names):
        try:
            with _backtest_process(output / "backtest.log", command, settings) as (process, startup):
                usage["worker_startup"] = startup
                exceeded_at = _monitor_backtest(process, stage_path, settings, usage, checkpoint=checkpoint)
            summary_path = output / "summary.json"
            if exceeded_at is not None:
                summary = _memory_limit_summary(usage, settings.memory_bytes, exceeded_at)
            else:
                if not summary_path.is_file():
                    raise RuntimeError(f"回测未产生 summary.json，退出码 {process.returncode}")
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
                if not isinstance(summary, dict):
                    raise RuntimeError("回测 summary.json 无效")
                summary["resource_usage"] = usage
            summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
            return summary
        finally:
            (output / "memory_usage.json").write_text(json.dumps(usage, ensure_ascii=False, indent=2), encoding="utf-8")


def run_experiment_process(
    directory: Path, command: dict, settings: WebWorkerSettings, lease, *, checkpoint: Callable[[], None]
) -> dict:
    with codex_sandbox_ownership(lease, [command["isolated"]["container_name"]]):
        with _worker_process(directory / "experiment.log", command) as process:
            deadline = time.monotonic() + min(settings.timeout_sec, 60) + 10
            while process.poll() is None:
                checkpoint()
                if time.monotonic() >= deadline:
                    raise TimeoutError("experiment worker timed out")
                rss = worker_tree_rss(process)
                if rss is not None and rss > settings.memory_bytes:
                    raise MemoryError("experiment worker exceeded memory budget")
                time.sleep(0.1)
            checkpoint()
            if process.returncode != 0:
                raise RuntimeError("isolated experiment failed")
            with (directory / "experiment.json").open("rb") as result:
                encoded = result.read(128 * 1024 + 1)
            if len(encoded) > 128 * 1024:
                raise ValueError("experiment result exceeds limit")
            decoded = json.loads(encoded)
            if type(decoded) is not dict:
                raise ValueError("invalid experiment result")
            return decoded
