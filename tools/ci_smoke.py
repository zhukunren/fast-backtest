"""用途:
- 作为轻量级本地 CI 冒烟入口，顺序执行 `compileall`、离线 smoke 和 `pytest -q`。
- 适合在提交前快速确认仓库没有明显语法问题或主链路回归。

用法:
- 直接运行：`python tools/ci_smoke.py`

说明:
- 任一步失败都会立即返回非零退出码。"""
from __future__ import annotations

import argparse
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


def build_arg_parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        description="运行本地 CI 冒烟检查：compileall、离线 smoke、pytest -q。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="示例:\n  python tools/ci_smoke.py",
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    parser.parse_args(argv)

    env = os.environ.copy()

    if _run([sys.executable, "-m", "compileall", "-q", "core", "backtest", "strategies", "data", "tests", "tools"], env=env) != 0:
        return 1
    if _run([sys.executable, "tests/test_offline_smoke.py"], env=env) != 0:
        return 1
    if _run([sys.executable, "-m", "pytest", "-q"], env=env) != 0:
        return 1

    print("[OK] ci_smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
