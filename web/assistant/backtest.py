"""Run unchanged, captured strategy source through the existing resident Web worker."""

from __future__ import annotations

import configparser
import hashlib
import json
import re
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from core.frames.pit_identity import pit_snapshot_from_root
from web.cache.generation import resolve_current_web_cache
from web.domains.codex.execution.agent_workspace import read_task_file
from web.library.worker_contract import WorkerSetup
from web.library.worker_process import LibraryWorkerProcess
from web.research.history import generation_summary
from web.runs.config import _LIBRARY_OVERRIDE_KEYS
from web.tasks.backtest_queue import WebWorkerSettings
from web.tasks.memory_admission import wait_for_worker_memory as _wait_for_memory


class DiagnosticWorker(LibraryWorkerProcess):
    """Reuse the worker protocol and guards, changing only its publication root."""

    worker_module = "web.assistant.backtest_worker"

    def __init__(self, *, library_root: Path, **kwargs):
        self.diagnostic_library_root = library_root
        super().__init__(**kwargs)

    def _send(self, message):
        if isinstance(message, WorkerSetup):
            message = replace(message, library_root=self.diagnostic_library_root)
        super()._send(message)

    def _worker_environment(self, environment: dict[str, str]) -> dict[str, str]:
        return {
            **environment,
            "WEB_STRATEGY_DEPLOYMENT_MANIFEST": str(self.diagnostic_library_root.parent / "deployment.json"),
        }


def validate_dates(values) -> dict[str, str]:
    if not isinstance(values, dict) or set(values) - {"start_time", "end_time"}:
        raise ValueError("诊断回测仅接受可选的起止日期，不接受源码、路径或其他策略")
    for value in values.values():
        if not isinstance(value, str) or not re.fullmatch(r"\d{8}", value):
            raise ValueError("回测日期必须为 YYYYMMDD")
        datetime.strptime(value, "%Y%m%d")
    if len(values) == 2 and values["start_time"] > values["end_time"]:
        raise ValueError("回测起止日期顺序无效")
    return values


def prepare_run(root: Path, run_id: str, dates: dict) -> tuple[Path, dict]:
    scope = json.loads((root / "context/scope.json").read_text(encoding="utf-8"))
    if not scope["can_backtest"]:
        raise ValueError("此会话的策略源码或 PIT 数据快照无法验证，无法进行诊断重跑，请新建分析")
    source = read_task_file(root / "context/strategy.py", root)
    if hashlib.sha256(source.encode("utf-8")).hexdigest() != scope["source_hash"]:
        raise ValueError("会话策略源码校验失败")
    execution_config = json.loads((root / "context/run_config.json").read_text(encoding="utf-8"))
    if (_LIBRARY_OVERRIDE_KEYS - {"strategy.module"}) - execution_config.keys():
        raise ValueError("旧会话的执行配置不完整，请新建分析后进行诊断回测")
    pit_root = execution_config.get("panel.pit_snapshot_root")
    if pit_root:
        identity = pit_snapshot_from_root(
            pit_root,
            snapshot_id=execution_config.get("panel.pit_snapshot_id", ""),
            expected_version=execution_config.get("panel.pit_snapshot_version", ""),
            verify_content=True,
        )
        if identity["identity_hash"] != scope.get("pit_identity_hash"):
            raise ValueError("会话 PIT 数据快照已改变，请恢复原快照后新建分析")
    library = root / "runs" / run_id / "library"
    owner = library / scope["strategy"]
    owner.mkdir(parents=True)
    (owner / "strategy.py").write_bytes(source.encode("utf-8"))
    config = configparser.ConfigParser(interpolation=None)
    config["strategy"] = {"module": "strategy.py"}
    for key, value in sorted(execution_config.items()):
        if key == "strategy.module":
            continue
        section, field = key.split(".", 1)
        if section not in config:
            config[section] = {}
        if isinstance(value, (list, tuple)):
            config[section][field] = ",".join(str(item) for item in value)
        elif isinstance(value, dict):
            config[section][field] = json.dumps(value, ensure_ascii=False)
        else:
            config[section][field] = str(int(value)) if isinstance(value, bool) else str(value)
    for key, value in validate_dates(dates).items():
        if "backtest" not in config:
            config["backtest"] = {}
        config["backtest"][key] = value
    with (owner / "config.ini").open("w", encoding="utf-8") as stream:
        config.write(stream)
    # Relocation does not grant trust: the captured bytes must still be admitted
    # at their original deployment path. The child receives only this one copy.
    from web.strategies.execution_trust import _trusted

    admission_path = root / "context/source_admission.json"
    admission = json.loads(read_task_file(admission_path, root)) if admission_path.is_file() else {}
    original = admission.get("source_path")
    if isinstance(original, str) and Path(original).is_absolute():
        from core.strategy_catalog import STRATEGY_LIBRARY, published_alias, published_source

        profile = published_alias(original, STRATEGY_LIBRARY.parent)
        if profile is not None:
            original = str(published_source(profile) or "")
    trusted = (
        isinstance(original, str)
        and Path(original).is_absolute()
        and admission.get("source_hash") == scope["source_hash"]
        and _trusted(Path(original).resolve(), scope["source_hash"])
    )
    entries = [{"path": str((owner / "strategy.py").resolve()), "sha256": scope["source_hash"]}] if trusted else []
    (library.parent / "deployment.json").write_text(
        json.dumps({"version": 1, "trusted_sources": entries}), encoding="utf-8"
    )
    return library, scope


def run_diagnostic(root: Path, run_id: str, dates: dict, lease, checkpoint, *, worker_factory=DiagnosticWorker) -> dict:
    library, scope = prepare_run(root, run_id, dates)
    settings = WebWorkerSettings.from_environment()
    _wait_for_memory(
        lease,
        settings.memory_bytes + settings.parent_reserve_bytes,
        resource_wait_sec=settings.resource_wait_sec,
        checkpoint=checkpoint,
    )
    worker = worker_factory(
        library_root=library,
        queue_owner=None,
        lease=lease,
        settings=settings,
        slot="assistant",
        work_dir=library.parent / "worker",
    )
    try:
        checkpoint()
        worker.submit(scope["strategy"], dates or None, None)
        result = None
        while result is None:
            checkpoint()
            result = worker.poll(settings.timeout_sec)
            if result is None:
                time.sleep(0.2)
        checkpoint()
        summary = {
            "request_id": run_id,
            "kind": "diagnostic_backtest",
            "status": result.get("status"),
            "error": result.get("error"),
            "original_generation_id": scope["generation_id"],
            "source_hash": scope["source_hash"],
            "date_overrides": dates,
            "evidence_limits": "使用当前框架与可用数据，不构成历史版本的精确复现；不修改策略库 current。",
        }
        try:
            snapshot = resolve_current_web_cache(library / scope["strategy"])
            summary["result"] = generation_summary(snapshot)
            summary["artifacts"] = str(snapshot.cache_dir.relative_to(root))
        except Exception:
            if result.get("status") not in {"failed", "error", "config_failed"}:
                raise RuntimeError("诊断回测缺少有效版本产物") from None
        (library.parent / "summary.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
        return summary
    finally:
        worker.close(force=True)
