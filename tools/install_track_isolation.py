"""用途:
- 为当前仓库安装 repo-local `core.hooksPath=.githooks`，启用轨道隔离相关 hook。
- 同时打印推荐的 `git worktree add` 命令，便于创建 V2/V3/integration 独立工作树。

用法:
- 直接运行：`python tools/install_track_isolation.py`

说明:
- 只修改当前仓库的本地 Git 配置，不会影响全局配置。"""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path


def _run_git_config(repo_root: Path, key: str, value: str) -> None:
    subprocess.run(
        ["git", "config", key, value],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def build_arg_parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        description="安装 repo-local `.githooks` 配置，并打印推荐的隔离 worktree 命令。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="示例:\n  python tools/install_track_isolation.py",
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    hooks_path = ".githooks"
    _run_git_config(repo_root, "core.hooksPath", hooks_path)

    base_dir = repo_root.parent
    repo_name = repo_root.name
    print(f"Installed repo-local hooksPath: {hooks_path}")
    print("Recommended isolated worktree commands:")
    print(f"  git worktree add \"{base_dir / (repo_name + '_v2')}\" -b track/v2/main HEAD")
    print(f"  git worktree add \"{base_dir / (repo_name + '_v3')}\" -b track/v3/main HEAD")
    print(f"  git worktree add \"{base_dir / (repo_name + '_integration')}\" -b integration/main HEAD")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
