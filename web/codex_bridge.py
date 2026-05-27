"""
Thin Codex CLI terminal bridge control plane.

This module intentionally does not emulate an interactive terminal. Real Codex
CLI sessions must run through a PTY/WebSocket adapter so colors, cursor control,
approval prompts, and resize behavior match the native CLI.
"""
from __future__ import annotations

import os
import re
import json
import hmac
import base64
import hashlib
import sqlite3
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

_web_root = Path(__file__).resolve().parent
_project_root = _web_root.parent

_SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_.:\-/]+$")
_SAFE_SESSION_ID = re.compile(r"^[A-Za-z0-9_\-]+$")

_DEFAULT_SANDBOX = "workspace-write"
_DEFAULT_APPROVAL = "on-request"
_DEFAULT_TOKEN_TTL_HOURS = 12
_BASE_ALLOWED_SANDBOXES = {"read-only", "workspace-write"}
_BASE_ALLOWED_APPROVALS = {"untrusted", "on-request"}

_sessions: dict[str, "CodexTerminalSession"] = {}


class CodexBridgeError(ValueError):
    """Structured error raised by the bridge control plane."""

    def __init__(self, code: str, message: str, *, status_code: int = 400, detail: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.detail = detail or {}

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.detail:
            payload["detail"] = self.detail
        return payload


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _argv_hash(*, argv: list[str], cwd: str) -> str:
    return _sha256_text(_json_dumps({"argv": argv, "cwd": cwd}))


@dataclass(frozen=True)
class CodexLaunchPlan:
    session_id: str
    cwd: str
    argv: list[str]
    prompt: str
    sandbox: str
    approval: str
    model: str = ""
    profile: str = ""
    profile_v2: str = ""
    no_alt_screen: bool = False
    env_policy: dict[str, Any] = field(default_factory=dict)
    workspace: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "cwd": self.cwd,
            "argv": list(self.argv),
            "prompt": self.prompt,
            "sandbox": self.sandbox,
            "approval": self.approval,
            "model": self.model,
            "profile": self.profile,
            "profile_v2": self.profile_v2,
            "no_alt_screen": self.no_alt_screen,
            "env_policy": dict(self.env_policy),
            "workspace": dict(self.workspace),
        }


@dataclass
class CodexTerminalSession:
    session_id: str
    user_id: str
    status: str
    created_at: str
    updated_at: str
    launch_plan: CodexLaunchPlan
    reason: str = ""
    workspace_path: str = ""
    token_expires_at: str = ""

    def to_dict(self, *, include_token: bool = False, terminal_token: str = "") -> dict[str, Any]:
        payload = {
            "session_id": self.session_id,
            "user_id": self.user_id,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "reason": self.reason,
            "workspace_path": self.workspace_path,
            "token_expires_at": self.token_expires_at,
            "launch_plan": self.launch_plan.to_dict(),
        }
        if include_token:
            payload["terminal_token"] = terminal_token
        return payload


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _utc_now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _env_flag(name: str) -> bool:
    return str(os.environ.get(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def _safe_user_id(value: object) -> str:
    text = str(value or "").strip() or "local"
    text = re.sub(r"[^A-Za-z0-9_\-]", "_", text)[:64].strip("_")
    return text or "local"


def _safe_optional_token(value: object, *, field_name: str, max_len: int = 120) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) > max_len or not _SAFE_TOKEN.fullmatch(text):
        raise CodexBridgeError(
            "invalid_launch_option",
            f"invalid {field_name}",
            detail={"field": field_name},
        )
    return text


def _safe_prompt(value: object) -> str:
    text = str(value or "").strip()
    if len(text) > 8000:
        raise CodexBridgeError(
            "invalid_launch_option",
            "prompt is too long",
            detail={"field": "prompt", "max_length": 8000},
        )
    return text


def _codex_command() -> str:
    configured = str(os.environ.get("WEB_CODEX_COMMAND") or "").strip()
    if configured:
        return configured
    return shutil.which("codex") or "codex"


def _codex_version(command: str) -> dict[str, Any]:
    resolved = shutil.which(command) if command == "codex" else command
    if not resolved:
        return {"available": False, "path": "", "version": "", "error": "codex_not_found"}
    try:
        completed = subprocess.run(
            [resolved, "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception as exc:
        return {
            "available": False,
            "path": str(resolved),
            "version": "",
            "error": str(exc),
        }
    output = (completed.stdout or completed.stderr or "").strip()
    return {
        "available": completed.returncode == 0,
        "path": str(resolved),
        "version": output,
        "error": "" if completed.returncode == 0 else output,
    }


def _allowed_sandboxes() -> set[str]:
    values = set(_BASE_ALLOWED_SANDBOXES)
    if _env_flag("WEB_CODEX_ALLOW_DANGER_FULL_ACCESS"):
        values.add("danger-full-access")
    return values


def _allowed_approvals() -> set[str]:
    values = set(_BASE_ALLOWED_APPROVALS)
    if _env_flag("WEB_CODEX_ALLOW_APPROVAL_NEVER"):
        values.add("never")
    return values


def _transport_status() -> dict[str, Any]:
    sidecar_url = _sidecar_url()
    sidecar_health = _sidecar_health(sidecar_url)
    if sidecar_health.get("available"):
        return {
            "available": True,
            "kind": "sidecar",
            "reason": "",
            "websocket_url": _sidecar_ws_url(sidecar_url),
            "health_url": f"{sidecar_url}/health",
            "sidecar": sidecar_health,
        }

    kind = str(os.environ.get("WEB_CODEX_TERMINAL_TRANSPORT") or "").strip().lower()
    adapter_ready = _env_flag("WEB_CODEX_TERMINAL_ADAPTER_READY")
    if kind in {"pty", "websocket", "sidecar"} and adapter_ready:
        return {
            "available": True,
            "kind": kind,
            "reason": "",
            "websocket_url": str(os.environ.get("WEB_CODEX_TERMINAL_WS_URL") or "").strip(),
        }
    return {
        "available": False,
        "kind": kind or "unconfigured",
        "reason": "pty_websocket_adapter_not_enabled",
        "websocket_url": _sidecar_ws_url(sidecar_url),
        "health_url": f"{sidecar_url}/health",
    }


def _sidecar_url() -> str:
    configured = str(os.environ.get("WEB_CODEX_TERMINAL_SIDECAR_URL") or "").strip().rstrip("/")
    if configured:
        return configured
    return "http://127.0.0.1:8765"


def _sidecar_ws_url(sidecar_url: str) -> str:
    configured = str(os.environ.get("WEB_CODEX_TERMINAL_WS_URL") or "").strip()
    if configured:
        return configured
    if sidecar_url.startswith("https://"):
        return "wss://" + sidecar_url[len("https://") :] + "/terminal"
    if sidecar_url.startswith("http://"):
        return "ws://" + sidecar_url[len("http://") :] + "/terminal"
    return "ws://127.0.0.1:8765/terminal"


def _sidecar_health(sidecar_url: str) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(f"{sidecar_url}/health", timeout=0.6) as response:
            if response.status != 200:
                return {"available": False, "error": f"http_{response.status}"}
            return {"available": True, "payload": response.read(4096).decode("utf-8", errors="replace")}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"available": False, "error": str(exc)}


def _sidecar_sessions(sidecar_url: str) -> set[str]:
    try:
        with urllib.request.urlopen(f"{sidecar_url}/sessions", timeout=0.6) as response:
            if response.status != 200:
                return set()
            payload = json.loads(response.read(65536).decode("utf-8", errors="replace"))
    except Exception:
        return set()
    items = payload.get("sessions") if isinstance(payload, dict) else []
    if not isinstance(items, list):
        return set()
    result = set()
    for item in items:
        if isinstance(item, dict):
            session_id = str(item.get("session_id") or "")
            if _SAFE_SESSION_ID.fullmatch(session_id):
                result.add(session_id)
    return result


def _data_dir() -> Path:
    configured = str(os.environ.get("WEB_CODEX_DATA_DIR") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return _web_root / "data" / "codex_terminal"


def _session_db_path() -> Path:
    configured = str(os.environ.get("WEB_CODEX_SESSION_DB") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return _data_dir() / "sessions.sqlite3"


def _transcript_dir() -> Path:
    configured = str(os.environ.get("WEB_CODEX_TRANSCRIPT_DIR") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return _data_dir() / "transcripts"


def _transcript_path(session_id: str) -> Path:
    if not _SAFE_SESSION_ID.fullmatch(session_id):
        raise CodexBridgeError("invalid_session_id", "invalid session id")
    return _transcript_dir() / f"{session_id}.jsonl"


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _secret_path() -> Path:
    configured = str(os.environ.get("WEB_CODEX_TERMINAL_SECRET_FILE") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return _data_dir() / "terminal_secret.txt"


def _secret_bytes() -> bytes:
    configured = str(os.environ.get("WEB_CODEX_TERMINAL_SECRET") or "").strip()
    if configured:
        return configured.encode("utf-8")
    path = _secret_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        return path.read_text(encoding="utf-8").strip().encode("utf-8")
    secret = _b64url_encode(os.urandom(32))
    path.write_text(secret, encoding="utf-8")
    return secret.encode("utf-8")


def _connect_db() -> sqlite3.Connection:
    db_path = _session_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            workspace_path TEXT NOT NULL,
            token_expires_at TEXT NOT NULL,
            reason TEXT NOT NULL,
            launch_plan_json TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS session_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            event_type TEXT NOT NULL,
            payload_json TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def _default_workspace_root() -> Path:
    configured = str(os.environ.get("WEB_CODEX_WORKSPACE_ROOT") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return _web_root / "user_workspaces" / "codex_terminal"


def _repo_cwd() -> Path:
    configured = str(os.environ.get("WEB_CODEX_DEFAULT_CWD") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return _project_root


def _workspace_mode() -> str:
    mode = str(os.environ.get("WEB_CODEX_WORKSPACE_MODE") or "worktree").strip().lower()
    if mode not in {"repo", "directory", "worktree"}:
        return "worktree"
    return mode


def _workspace_path(user_id: str, session_id: str) -> Path:
    return _default_workspace_root() / _safe_user_id(user_id) / session_id


def _prepare_workspace(*, user_id: str, session_id: str) -> dict[str, Any]:
    mode = _workspace_mode()
    repo = _repo_cwd()
    workspace = _workspace_path(user_id, session_id)
    if mode == "repo":
        return {
            "mode": "repo",
            "path": str(repo),
            "created": False,
            "isolation": "shared_repo_cwd",
        }
    workspace.parent.mkdir(parents=True, exist_ok=True)
    if mode == "directory":
        workspace.mkdir(parents=True, exist_ok=True)
        return {
            "mode": "directory",
            "path": str(workspace),
            "created": True,
            "isolation": "empty_session_directory",
        }

    if workspace.exists():
        return {
            "mode": "worktree",
            "path": str(workspace),
            "created": False,
            "isolation": "git_worktree",
        }
    branch = f"codex-terminal/{session_id}"
    try:
        subprocess.run(
            ["git", "worktree", "add", "-b", branch, str(workspace), "HEAD"],
            cwd=str(repo),
            check=True,
            capture_output=True,
            timeout=60,
        )
    except Exception as exc:
        raise CodexBridgeError(
            "workspace_prepare_failed",
            "failed to create session worktree",
            status_code=500,
            detail={"workspace": str(workspace), "error": str(exc)},
        ) from exc
    return {
        "mode": "worktree",
        "path": str(workspace),
        "created": True,
        "isolation": "git_worktree",
        "branch": branch,
    }


def _session_id() -> str:
    return f"codex-{uuid4().hex[:12]}"


def _make_terminal_token(*, session_id: str, user_id: str, plan: CodexLaunchPlan, expires_at: datetime) -> str:
    body = {
        "scope": "codex-terminal",
        "session_id": session_id,
        "user_id": user_id,
        "exp": int(expires_at.timestamp()),
        "argv_hash": _argv_hash(argv=plan.argv, cwd=plan.cwd),
    }
    encoded = _b64url_encode(_json_dumps(body).encode("utf-8"))
    signature = hmac.new(_secret_bytes(), encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def _session_from_row(row: sqlite3.Row) -> CodexTerminalSession:
    plan_data = json.loads(str(row["launch_plan_json"]))
    plan = CodexLaunchPlan(
        session_id=str(plan_data.get("session_id") or row["session_id"]),
        cwd=str(plan_data.get("cwd") or ""),
        argv=[str(item) for item in plan_data.get("argv", [])],
        prompt=str(plan_data.get("prompt") or ""),
        sandbox=str(plan_data.get("sandbox") or ""),
        approval=str(plan_data.get("approval") or ""),
        model=str(plan_data.get("model") or ""),
        profile=str(plan_data.get("profile") or ""),
        profile_v2=str(plan_data.get("profile_v2") or ""),
        no_alt_screen=bool(plan_data.get("no_alt_screen", False)),
        env_policy=dict(plan_data.get("env_policy") or {}),
        workspace=dict(plan_data.get("workspace") or {}),
    )
    return CodexTerminalSession(
        session_id=str(row["session_id"]),
        user_id=str(row["user_id"]),
        status=str(row["status"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        launch_plan=plan,
        reason=str(row["reason"]),
        workspace_path=str(row["workspace_path"]),
        token_expires_at=str(row["token_expires_at"]),
    )


def _record_session(session: CodexTerminalSession) -> None:
    with _connect_db() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO sessions (
                session_id, user_id, status, created_at, updated_at, workspace_path,
                token_expires_at, reason, launch_plan_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session.session_id,
                session.user_id,
                session.status,
                session.created_at,
                session.updated_at,
                session.workspace_path,
                session.token_expires_at,
                session.reason,
                _json_dumps(session.launch_plan.to_dict()),
            ),
        )
        conn.execute(
            """
            INSERT INTO session_events (session_id, created_at, event_type, payload_json)
            VALUES (?, ?, ?, ?)
            """,
            (
                session.session_id,
                session.updated_at,
                "session_created",
                _json_dumps({"status": session.status, "workspace_path": session.workspace_path}),
            ),
        )
        conn.commit()


def _get_session(session_id: str, *, user_id: str = "local") -> CodexTerminalSession:
    if not _SAFE_SESSION_ID.fullmatch(session_id):
        raise CodexBridgeError("invalid_session_id", "invalid session id")
    with _connect_db() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_id = ? AND user_id = ?",
            (session_id, _safe_user_id(user_id)),
        ).fetchone()
    if row is None:
        raise CodexBridgeError("session_not_found", "session not found", status_code=404)
    return _session_from_row(row)


def _update_session_status(session_id: str, *, status: str, reason: str = "", payload: dict[str, Any] | None = None) -> CodexTerminalSession:
    now = _utc_now()
    with _connect_db() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row is None:
            raise CodexBridgeError("session_not_found", "session not found", status_code=404)
        session = _session_from_row(row)
        next_reason = reason or session.reason
        conn.execute(
            "UPDATE sessions SET status = ?, updated_at = ?, reason = ? WHERE session_id = ?",
            (status, now, next_reason, session_id),
        )
        conn.execute(
            """
            INSERT INTO session_events (session_id, created_at, event_type, payload_json)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, now, status, _json_dumps(payload or {})),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
    return _session_from_row(row)


def _list_session_rows(*, user_id: str) -> list[sqlite3.Row]:
    with _connect_db() as conn:
        return conn.execute(
            "SELECT * FROM sessions WHERE user_id = ? ORDER BY created_at DESC LIMIT 500",
            (_safe_user_id(user_id),),
        ).fetchall()


def bridge_status(*, user_id: str = "local") -> dict[str, Any]:
    command = _codex_command()
    codex = _codex_version(command)
    transport = _transport_status()
    sessions = list_sessions(user_id=user_id)
    return {
        "ok": True,
        "bridge": {
            "enabled": True,
            "mode": "control-plane",
            "description": "thin Codex CLI launch/session control plane",
        },
        "codex": codex,
        "transport": transport,
        "workspace": {
            "default_cwd": str(_repo_cwd()),
            "workspace_root": str(_default_workspace_root()),
            "strategy": _workspace_mode(),
            "isolation": "per_session_workspace",
        },
        "policy": {
            "default_sandbox": _DEFAULT_SANDBOX,
            "default_approval": _DEFAULT_APPROVAL,
            "allowed_sandboxes": sorted(_allowed_sandboxes(), key=str.casefold),
            "allowed_approvals": sorted(_allowed_approvals(), key=str.casefold),
            "danger_full_access_allowed": _env_flag("WEB_CODEX_ALLOW_DANGER_FULL_ACCESS"),
            "approval_never_allowed": _env_flag("WEB_CODEX_ALLOW_APPROVAL_NEVER"),
        },
        "sessions": {
            "active_count": sum(1 for item in sessions if item.get("status") in {"pending_client_attach", "running"}),
            "known_count": len(sessions),
        },
    }


def build_launch_plan(payload: dict[str, Any] | None = None, *, user_id: str = "local") -> CodexLaunchPlan:
    data = payload or {}
    if not isinstance(data, dict):
        raise CodexBridgeError("invalid_payload", "payload must be an object")

    sandbox = str(data.get("sandbox") or _DEFAULT_SANDBOX).strip()
    if sandbox not in _allowed_sandboxes():
        raise CodexBridgeError(
            "launch_option_blocked",
            "sandbox is not allowed by bridge policy",
            detail={"sandbox": sandbox, "allowed": sorted(_allowed_sandboxes(), key=str.casefold)},
        )

    approval = str(data.get("approval") or _DEFAULT_APPROVAL).strip()
    if approval not in _allowed_approvals():
        raise CodexBridgeError(
            "launch_option_blocked",
            "approval policy is not allowed by bridge policy",
            detail={"approval": approval, "allowed": sorted(_allowed_approvals(), key=str.casefold)},
        )

    model = _safe_optional_token(data.get("model"), field_name="model")
    profile = _safe_optional_token(data.get("profile"), field_name="profile")
    profile_v2 = _safe_optional_token(data.get("profile_v2"), field_name="profile_v2")
    prompt = _safe_prompt(data.get("prompt"))
    no_alt_screen = bool(data.get("no_alt_screen", False))

    session_id = str(data.get("session_id") or _session_id())
    if not _SAFE_SESSION_ID.fullmatch(session_id):
        raise CodexBridgeError(
            "invalid_launch_option",
            "invalid session_id",
            detail={"field": "session_id"},
        )
    workspace = _prepare_workspace(user_id=user_id, session_id=session_id)
    cwd = Path(str(workspace["path"]))
    command = _codex_command()
    argv = [
        command,
        "--cd",
        str(cwd),
        "--sandbox",
        sandbox,
        "--ask-for-approval",
        approval,
    ]
    if no_alt_screen:
        argv.append("--no-alt-screen")
    if model:
        argv.extend(["--model", model])
    if profile:
        argv.extend(["--profile", profile])
    if profile_v2:
        argv.extend(["--profile-v2", profile_v2])
    if prompt:
        argv.append(prompt)

    return CodexLaunchPlan(
        session_id=session_id,
        cwd=str(cwd),
        argv=argv,
        prompt=prompt,
        sandbox=sandbox,
        approval=approval,
        model=model,
        profile=profile,
        profile_v2=profile_v2,
        no_alt_screen=no_alt_screen,
        env_policy={
            "inherit_host_env": False,
            "passthrough": ["PATH", "SystemRoot", "USERPROFILE"],
            "notes": "PTY sidecar must opt in to additional secret passthrough explicitly.",
        },
        workspace=workspace,
    )


def list_sessions(*, user_id: str = "local") -> list[dict[str, Any]]:
    rows = _list_session_rows(user_id=user_id)
    return [_session_from_row(row).to_dict() for row in rows]


def get_session(session_id: str, *, user_id: str = "local") -> CodexTerminalSession:
    return _get_session(session_id, user_id=_safe_user_id(user_id))


def create_session(payload: dict[str, Any] | None = None, *, user_id: str = "local") -> tuple[CodexTerminalSession, str]:
    safe_user_id = _safe_user_id(user_id)
    plan = build_launch_plan(payload, user_id=safe_user_id)
    transport = _transport_status()
    if not transport.get("available"):
        raise CodexBridgeError(
            "terminal_transport_unavailable",
            "PTY/WebSocket transport is not enabled; refusing to start a fake Codex terminal",
            status_code=501,
            detail={
                "transport": transport,
                "launch_plan": plan.to_dict(),
            },
        )

    now_dt = _utc_now_dt()
    now = now_dt.isoformat(timespec="seconds")
    expires_at = now_dt + timedelta(hours=_DEFAULT_TOKEN_TTL_HOURS)
    terminal_token = _make_terminal_token(
        session_id=plan.session_id,
        user_id=safe_user_id,
        plan=plan,
        expires_at=expires_at,
    )
    session = CodexTerminalSession(
        session_id=plan.session_id,
        user_id=safe_user_id,
        status="pending_client_attach",
        created_at=now,
        updated_at=now,
        launch_plan=plan,
        reason="spawn_delegated_to_pty_sidecar",
        workspace_path=plan.cwd,
        token_expires_at=expires_at.isoformat(timespec="seconds"),
    )
    _sessions[session.session_id] = session
    _record_session(session)
    return session, terminal_token


def issue_attach_token(session_id: str, *, user_id: str = "local") -> tuple[CodexTerminalSession, str]:
    safe_user_id = _safe_user_id(user_id)
    session = _get_session(session_id, user_id=safe_user_id)
    expires_at = _utc_now_dt() + timedelta(hours=_DEFAULT_TOKEN_TTL_HOURS)
    token = _make_terminal_token(
        session_id=session.session_id,
        user_id=safe_user_id,
        plan=session.launch_plan,
        expires_at=expires_at,
    )
    return session, token


def read_transcript_tail(session_id: str, *, user_id: str = "local", lines: int = 200) -> dict[str, Any]:
    session = _get_session(session_id, user_id=user_id)
    limit = min(max(int(lines or 200), 1), 1000)
    path = _transcript_path(session.session_id)
    if not path.is_file():
        return {"session_id": session.session_id, "entries": [], "path": str(path)}
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
    entries = []
    for line in raw_lines:
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            entries.append({"type": "invalid_jsonl", "raw": line})
    return {"session_id": session.session_id, "entries": entries, "path": str(path)}


def mark_session_running(session_id: str, *, pid: int | None = None) -> CodexTerminalSession:
    return _update_session_status(session_id, status="running", reason="pty_started", payload={"pid": pid})


def mark_session_exited(session_id: str, *, exit_code: int | None = None, signal: int | str | None = None) -> CodexTerminalSession:
    return _update_session_status(
        session_id,
        status="exited",
        reason="pty_exited",
        payload={"exit_code": exit_code, "signal": signal},
    )


def mark_session_kill_requested(session_id: str) -> CodexTerminalSession:
    return _update_session_status(session_id, status="kill_requested", reason="user_requested_kill")


def reconcile_sessions(*, user_id: str = "local") -> dict[str, Any]:
    active = _sidecar_sessions(_sidecar_url())
    changed = []
    for row in _list_session_rows(user_id=user_id):
        session = _session_from_row(row)
        if session.status in {"pending_client_attach", "running", "kill_requested"} and session.session_id not in active:
            next_session = _update_session_status(
                session.session_id,
                status="detached",
                reason="sidecar_session_not_active",
                payload={"active_sidecar_sessions": sorted(active, key=str.casefold)},
            )
            changed.append(next_session.to_dict())
    return {"active_sidecar_sessions": sorted(active, key=str.casefold), "changed": changed}


def cleanup_sessions(*, user_id: str = "local", apply: bool = False) -> dict[str, Any]:
    safe_user_id = _safe_user_id(user_id)
    workspace_user_root = (_default_workspace_root() / safe_user_id).resolve()
    cleaned = []
    blocked = []
    candidates = []
    removable_statuses = {"exited", "detached", "kill_requested", "cleaned"}
    for row in _list_session_rows(user_id=safe_user_id):
        session = _session_from_row(row)
        if session.status not in removable_statuses:
            continue
        workspace_path = Path(session.workspace_path)
        transcript_path = _transcript_path(session.session_id)
        workspace_allowed = _is_relative_to(workspace_path, workspace_user_root)
        transcript_allowed = _is_relative_to(transcript_path, _transcript_dir())
        item = {
            "session_id": session.session_id,
            "status": session.status,
            "workspace_path": str(workspace_path),
            "workspace_exists": workspace_path.exists(),
            "workspace_allowed": workspace_allowed,
            "transcript_path": str(transcript_path),
            "transcript_exists": transcript_path.exists(),
            "transcript_allowed": transcript_allowed,
        }
        candidates.append(item)
        if not (workspace_allowed and transcript_allowed):
            blocked.append(item)
            continue
        if apply:
            if workspace_path.exists():
                shutil.rmtree(workspace_path)
            if transcript_path.exists():
                transcript_path.unlink()
            _update_session_status(session.session_id, status="cleaned", reason="cleanup_apply")
            cleaned.append(item)
    return {"apply": apply, "candidates": candidates, "cleaned": cleaned, "blocked": blocked}


__all__ = [
    "CodexBridgeError",
    "build_launch_plan",
    "bridge_status",
    "create_session",
    "get_session",
    "issue_attach_token",
    "list_sessions",
    "mark_session_exited",
    "mark_session_kill_requested",
    "mark_session_running",
    "read_transcript_tail",
    "reconcile_sessions",
    "cleanup_sessions",
]
