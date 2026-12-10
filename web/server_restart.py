"""Restart an opted-in systemd main process after a persisted update result."""

from __future__ import annotations

import os
import signal
from threading import Event, Lock, Timer
from uuid import uuid4

from flask import jsonify, request

from web.operations.logs import log_event
from web.operations.restart import RESTART_PENDING as _PENDING

_PENDING_LOCK = Lock()
_PENDING_TOKEN: object | None = None
SERVER_INSTANCE_ID = uuid4().hex


class RestartScheduleError(RuntimeError):
    pass


def _claim_pending(token: object) -> None:
    global _PENDING_TOKEN
    with _PENDING_LOCK:
        if _PENDING.is_set():
            raise RestartScheduleError("服务已经安排重启，请稍后重试")
        _PENDING_TOKEN = token
        _PENDING.set()


def _release_pending(token: object) -> None:
    global _PENDING_TOKEN
    with _PENDING_LOCK:
        if _PENDING_TOKEN is token:
            _PENDING_TOKEN = None
            _PENDING.clear()


def automatic_restart_enabled() -> bool:
    """Forked WSGI workers and unsupervised launches must never exit here."""
    return (
        os.environ.get("WEB_GITHUB_UPDATE_AUTO_RESTART", "").strip().casefold() in {"1", "true", "yes", "on"}
        and os.name == "posix"
        and bool(os.environ.get("INVOCATION_ID"))
        and os.environ.get("SYSTEMD_EXEC_PID") == str(os.getpid())
    )


def reject_during_restart():
    if _PENDING.is_set() and request.method not in {"GET", "HEAD", "OPTIONS"}:
        return jsonify({"error": "server_restarting", "message": "服务正在重启，请稍后重试"}), 503, {"Retry-After": "3"}
    return None


class RestartTicket:
    """Keep submissions blocked until the old process exits or restart is cancelled."""

    def __init__(self) -> None:
        self._token = object()
        self._ready = Event()
        self._cancelled = Event()
        self._timer = Timer(3.0, self._restart)
        self._timer.daemon = True
        _claim_pending(self._token)
        try:
            self._timer.start()
        except RuntimeError as exc:
            _release_pending(self._token)
            raise RestartScheduleError("更新已写入，但无法安排自动重启，请手动重启 Web 服务") from exc

    def complete(self) -> None:
        self._ready.set()

    def cancel(self) -> None:
        self._cancelled.set()
        self._ready.set()
        self._timer.cancel()
        _release_pending(self._token)

    def _restart(self) -> None:
        if not self._ready.wait(timeout=30) or self._cancelled.is_set():
            _release_pending(self._token)
            return
        try:
            log_event("WARNING", "maintenance", "Web service restarting after completed version update")
            os.kill(os.getpid(), signal.SIGTERM)
        except OSError as exc:
            _release_pending(self._token)
            log_event("ERROR", "maintenance", "Automatic Web restart failed; manual restart required", error=str(exc))


def prepare_restart() -> RestartTicket | None:
    if not automatic_restart_enabled():
        return None
    return RestartTicket()
