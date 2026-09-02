from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any


def run_git(command: list[str], *, cwd: Path, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
    env = os.environ.copy()
    configured_work_tree = str(env.get("GIT_WORK_TREE") or "").strip()
    if configured_work_tree:
        try:
            same_work_tree = Path(configured_work_tree).resolve() == cwd.resolve()
        except OSError:
            same_work_tree = False
        if not same_work_tree:
            for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
                env.pop(key, None)
    return subprocess.run(command, cwd=cwd, env=env, **kwargs)


__all__ = ["run_git"]
