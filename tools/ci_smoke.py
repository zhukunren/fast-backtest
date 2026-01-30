from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _run(cmd: list[str], *, env: dict | None = None) -> int:
    print(f"[RUN] {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=str(ROOT), env=env)
    if result.returncode != 0:
        print(f"[FAIL] command failed: {' '.join(cmd)}")
    return result.returncode


def main() -> int:
    env = os.environ.copy()

    if _run([sys.executable, "-m", "compileall", "-q", "core", "backtest", "strategies", "data", "tests", "tools"], env=env) != 0:
        return 1
    if _run([sys.executable, "tests/test_schema.py"], env=env) != 0:
        return 1
    if _run([sys.executable, "tests/test_offline_smoke.py"], env=env) != 0:
        return 1

    print("[OK] ci_smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
