"""Install repo-local hook settings for V2/V3 isolated tracks."""
from __future__ import annotations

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


def main() -> int:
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
