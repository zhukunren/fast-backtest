"""Minimal inherited state for the trusted SDK control process."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Mapping

_PLATFORM_KEYS = ("SYSTEMROOT", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT")
_PROCESS_KEYS = (*_PLATFORM_KEYS, "PATH", "LANG", "LC_ALL", "TZ", "SSL_CERT_FILE", "SSL_CERT_DIR")


def checkout_python(root: Path) -> Path:
    venv_python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return venv_python if venv_python.is_file() else Path(sys.executable).absolute()


def sdk_process_environment(
    *, executable: Path, workspace: Path, environ: Mapping[str, str] | None = None
) -> dict[str, str]:
    source = os.environ if environ is None else environ
    env = {key: source[key] for key in _PLATFORM_KEYS if key in source}
    paths = [str(executable.resolve().parent), str(Path(sys.executable).resolve().parent)]
    if os.name == "nt":
        system_root = source.get("SYSTEMROOT") or source.get("SystemRoot")
        if system_root:
            paths.append(str(Path(system_root) / "System32"))
    else:
        paths.extend(("/usr/bin", "/bin"))
    env.update(
        PATH=os.pathsep.join(dict.fromkeys(paths)),
        TEMP=str(workspace / "tmp"),
        TMP=str(workspace / "tmp"),
        TMPDIR=str(workspace / "tmp"),
        HOME=str(workspace),
        USERPROFILE=str(workspace),
        PYTHONIOENCODING="utf-8",
        PYTHONUTF8="1",
        PYTHONNOUSERSITE="1",
    )
    return env


def project_process_environment(*, executable: Path, workspace: Path) -> dict[str, str]:
    env = sdk_process_environment(executable=executable, workspace=workspace)
    env.update({key: os.environ[key] for key in (*_PROCESS_KEYS, "OPENAI_API_KEY") if key in os.environ})
    return env


def backtest_process_environment() -> dict[str, str]:
    from config.config_cache import RUNTIME_CONFIG_ENV_KEYS

    runtime_keys = (
        "HOME",
        "USERPROFILE",
        "TMP",
        "TEMP",
        "TMPDIR",
        "APPDATA",
        "LOCALAPPDATA",
        "DOCKER_HOST",
        "DOCKER_CONFIG",
        "DOCKER_CONTEXT",
        "DOCKER_TLS_VERIFY",
        "DOCKER_CERT_PATH",
        "XDG_RUNTIME_DIR",
        "WEB_CODEX_SANDBOX_IMAGE",
        "WEB_STRATEGY_DEPLOYMENT_MANIFEST",
        "WEB_TASK_STATE_DB",
        "WEB_TASK_HEARTBEAT_SEC",
        "WEB_TASK_LEASE_TIMEOUT_SEC",
        "ALLOW_UNSAFE_STRATEGY_PATH",
    )
    return {
        key: os.environ[key] for key in (*_PROCESS_KEYS, *runtime_keys, *RUNTIME_CONFIG_ENV_KEYS) if key in os.environ
    }
