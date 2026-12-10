"""Versioned, validated messages for the resident Web worker process."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import AbstractSet, Any, Literal, Mapping, TypeAlias, cast
from uuid import uuid4

from web.tasks.lease import TaskLeaseBinding

WORKER_PROTOCOL_VERSION = 2
RunStatus: TypeAlias = Literal["completed", "cached", "no_signal", "failed", "config_failed", "error"]
RUN_STATUSES = frozenset({"completed", "cached", "no_signal", "failed", "config_failed", "error"})


class WorkerProtocolError(ValueError):
    """A message cannot be used safely by this version of the worker."""


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise WorkerProtocolError("worker message must be an object")
    return value


def _fields(payload: Mapping[str, Any], required: AbstractSet[str], optional: AbstractSet[str] = frozenset()) -> None:
    if required - payload.keys() or payload.keys() - required - optional:
        raise WorkerProtocolError("worker message has missing or unsupported fields")


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise WorkerProtocolError(f"{name} must be a non-empty string")
    return value


def _number(value: object, name: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WorkerProtocolError(f"{name} must be numeric")
    try:
        number = float(value)
    except OverflowError as exc:
        raise WorkerProtocolError(f"{name} must be finite") from exc
    if not math.isfinite(number) or number < 0 or (positive and number == 0):
        raise WorkerProtocolError(f"{name} must be finite and {'positive' if positive else 'non-negative'}")
    return number


def _integer(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise WorkerProtocolError(f"{name} must be a positive integer")
    return value


def _path(value: object, name: str) -> Path:
    path = Path(_text(value, name))
    if not path.is_absolute():
        raise WorkerProtocolError(f"{name} must be absolute")
    return path


def _window(value: object, *, partial: bool = False) -> dict[str, str] | None:
    if value is None:
        return None
    payload = _object(value)
    keys = {"start_time", "end_time"}
    _fields(payload, set() if partial else keys, keys if partial else set())
    window = {}
    for key in sorted(payload):
        text = _text(payload[key], key)
        try:
            parsed = datetime.strptime(text, "%Y%m%d")
        except ValueError as exc:
            raise WorkerProtocolError(f"{key} must be YYYYMMDD") from exc
        if parsed.strftime("%Y%m%d") != text:
            raise WorkerProtocolError(f"{key} must be YYYYMMDD")
        window[key] = text
    if set(window) == keys and window["start_time"] > window["end_time"]:
        raise WorkerProtocolError("worker date window is reversed")
    return window


def _header(payload: Mapping[str, Any], kind: str) -> None:
    if type(payload.get("schema_version")) is not int or payload["schema_version"] != WORKER_PROTOCOL_VERSION:
        raise WorkerProtocolError("unsupported worker protocol version")
    if payload.get("kind") != kind:
        raise WorkerProtocolError(f"expected worker {kind} message")


def _envelope(kind: str, **values: Any) -> dict[str, Any]:
    return {"schema_version": WORKER_PROTOCOL_VERSION, "kind": kind, **values}


@dataclass(frozen=True)
class WorkerSetup:
    binding: TaskLeaseBinding
    memory_bytes: int
    kernel_threads: int
    library_root: Path
    worker_id: str = field(default_factory=lambda: uuid4().hex)

    def to_payload(self) -> dict[str, Any]:
        binding = self.binding
        return _envelope(
            "setup",
            binding={
                "state_db": str(binding.state_db),
                "state_key": binding.state_key,
                "current_key": binding.current_key,
                "lease_timeout_sec": binding.lease_timeout_sec,
                "task_id": binding.task_id,
                "owner_token": binding.owner_token,
            },
            memory_bytes=self.memory_bytes,
            kernel_threads=self.kernel_threads,
            library_root=str(self.library_root),
            worker_id=self.worker_id,
        )

    @classmethod
    def from_payload(cls, value: object) -> "WorkerSetup":
        payload = _object(value)
        _header(payload, "setup")
        _fields(
            payload,
            {"schema_version", "kind", "binding", "memory_bytes", "kernel_threads", "library_root", "worker_id"},
        )
        if not isinstance(payload["worker_id"], str) or not re.fullmatch(r"[0-9a-f]{32}", payload["worker_id"]):
            raise WorkerProtocolError("worker_id must be a private worker identity")
        binding = _object(payload["binding"])
        _fields(binding, {"state_db", "state_key", "current_key", "lease_timeout_sec", "task_id", "owner_token"})
        return cls(
            binding=TaskLeaseBinding(
                state_db=_path(binding["state_db"], "state_db"),
                state_key=_text(binding["state_key"], "state_key"),
                current_key=_text(binding["current_key"], "current_key"),
                lease_timeout_sec=_number(binding["lease_timeout_sec"], "lease_timeout_sec", positive=True),
                task_id=_text(binding["task_id"], "task_id"),
                owner_token=_text(binding["owner_token"], "owner_token"),
            ),
            memory_bytes=_integer(payload["memory_bytes"], "memory_bytes"),
            kernel_threads=_integer(payload["kernel_threads"], "kernel_threads"),
            library_root=_path(payload["library_root"], "library_root"),
            worker_id=payload["worker_id"],
        )


@dataclass(frozen=True)
class WorkerJob:
    task_id: str
    job_id: int
    name: str
    date_overrides: dict[str, str] | None
    preflight_window: dict[str, str] | None
    result_path: Path

    def to_payload(self) -> dict[str, Any]:
        return _envelope(
            "job",
            task_id=self.task_id,
            job_id=self.job_id,
            name=self.name,
            date_overrides=self.date_overrides,
            preflight_window=self.preflight_window,
            result_path=str(self.result_path),
        )

    @classmethod
    def from_payload(cls, value: object) -> "WorkerJob":
        payload = _object(value)
        _header(payload, "job")
        _fields(
            payload,
            {
                "schema_version",
                "kind",
                "task_id",
                "job_id",
                "name",
                "date_overrides",
                "preflight_window",
                "result_path",
            },
        )
        name = _text(payload["name"], "name")
        if name in {".", ".."} or "/" in name or "\\" in name:
            raise WorkerProtocolError("worker strategy name must be a directory name")
        return cls(
            task_id=_text(payload["task_id"], "task_id"),
            job_id=_integer(payload["job_id"], "job_id"),
            name=name,
            date_overrides=_window(payload["date_overrides"], partial=True),
            preflight_window=_window(payload["preflight_window"]),
            result_path=_path(payload["result_path"], "result_path"),
        )


@dataclass(frozen=True)
class WorkerShutdown:
    task_id: str

    def to_payload(self) -> dict[str, Any]:
        return _envelope("shutdown", task_id=self.task_id)


WorkerCommand: TypeAlias = WorkerSetup | WorkerJob | WorkerShutdown


def decode_command(value: object) -> WorkerCommand:
    payload = _object(value)
    kind = payload.get("kind")
    if kind == "setup":
        return WorkerSetup.from_payload(payload)
    if kind == "job":
        return WorkerJob.from_payload(payload)
    _header(payload, "shutdown")
    _fields(payload, {"schema_version", "kind", "task_id"})
    return WorkerShutdown(_text(payload["task_id"], "task_id"))


def parse_message(raw: str | bytes) -> dict[str, Any]:
    def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for key, value in pairs:
            if key in payload:
                raise WorkerProtocolError("duplicate worker message field")
            payload[key] = value
        return payload

    def reject_constant(value: str) -> None:
        raise WorkerProtocolError(f"non-finite worker message value: {value}")

    try:
        return _object(json.loads(raw, object_pairs_hook=unique_fields, parse_constant=reject_constant))
    except (ValueError, UnicodeError) as exc:
        raise WorkerProtocolError(f"invalid worker message: {exc}") from exc


@dataclass(frozen=True)
class WorkerResult:
    task_id: str
    job_id: int
    name: str
    status: RunStatus
    duration_sec: float
    module: str = ""
    error: str | None = None
    publication_required: bool = False
    worker: dict[str, Any] | None = None

    def to_run_result(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "name": self.name,
            "module": self.module,
            "status": self.status,
            "error": self.error,
            "duration_sec": self.duration_sec,
        }
        if self.publication_required:
            result["publication_required"] = True
        if self.worker is not None:
            result["worker"] = self.worker
        return result

    def to_payload(self) -> dict[str, Any]:
        return _envelope("result", task_id=self.task_id, job_id=self.job_id, result=self.to_run_result())

    @classmethod
    def from_payload(cls, value: object) -> "WorkerResult":
        payload = _object(value)
        _header(payload, "result")
        _fields(payload, {"schema_version", "kind", "task_id", "job_id", "result"})
        result = _object(payload["result"])
        _fields(result, {"name", "status", "duration_sec"}, {"module", "error", "publication_required", "worker"})
        status = result["status"]
        if not isinstance(status, str) or status not in RUN_STATUSES:
            raise WorkerProtocolError("unsupported worker result status")
        error = result.get("error")
        if error is not None and not isinstance(error, str):
            raise WorkerProtocolError("worker result error must be a string or null")
        publication = result.get("publication_required", False)
        if type(publication) is not bool or (publication and status not in {"failed", "config_failed", "error"}):
            raise WorkerProtocolError("publication_required is only allowed for failures")
        module = result.get("module", "")
        if not isinstance(module, str):
            raise WorkerProtocolError("worker result module must be a string")
        worker = result.get("worker")
        if worker is not None:
            worker = _object(worker)
            _fields(worker, {"pid", "kernel_threads", "stock_basic_cache", "runtime_cache"})
            _integer(worker["pid"], "pid")
            _integer(worker["kernel_threads"], "kernel_threads")
            _object(worker["stock_basic_cache"])
            _object(worker["runtime_cache"])
        return cls(
            task_id=_text(payload["task_id"], "task_id"),
            job_id=_integer(payload["job_id"], "job_id"),
            name=_text(result["name"], "name"),
            status=cast(RunStatus, status),
            duration_sec=_number(result["duration_sec"], "duration_sec"),
            module=module,
            error=error,
            publication_required=publication,
            worker=worker,
        )

    @classmethod
    def from_run_result(cls, job: WorkerJob, result: dict[str, Any]) -> "WorkerResult":
        parsed = cls.from_payload(_envelope("result", task_id=job.task_id, job_id=job.job_id, result=result))
        parsed.validate_identity(job)
        return parsed

    def validate_identity(self, job: WorkerJob) -> None:
        if (self.task_id, self.job_id, self.name) != (job.task_id, job.job_id, job.name):
            raise WorkerProtocolError("worker result task, job or strategy identity mismatch")


def encode_message(message: WorkerCommand | WorkerResult) -> str:
    payload = message.to_payload()
    if isinstance(message, WorkerResult):
        WorkerResult.from_payload(payload)
    else:
        decode_command(payload)
    return json.dumps(payload, ensure_ascii=True, allow_nan=False)
