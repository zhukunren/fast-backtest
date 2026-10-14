"""Minimal inherited state for the trusted SDK control process."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Mapping


def sdk_process_environment(
    *, executable: Path, workspace: Path, environ: Mapping[str, str] | None = None
) -> dict[str, str]:
    source = os.environ if environ is None else environ
    env = {key: source[key] for key in ("SYSTEMROOT", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT") if key in source}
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
