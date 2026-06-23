from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INDEX_URL = "https://test.pypi.org/simple/"
DEFAULT_EXTRA_INDEX_URL = "https://pypi.org/simple/"
EXAMPLE_SCRIPTS = ("quickstart.py", "custom_strategy.py", "cross_sectional_rank.py")


def read_project_version() -> str:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def build_install_command(
    *,
    python_exe: Path,
    package: str,
    version: str,
    index_url: str,
    extra_index_url: str,
    upgrade_pip: bool = False,
) -> list[str]:
    if upgrade_pip:
        return [str(python_exe), "-m", "pip", "install", "--upgrade", "pip"]

    package_spec = f"{package}=={version}" if version else package
    command = [
        str(python_exe),
        "-m",
        "pip",
        "install",
        "--index-url",
        index_url,
    ]
    if extra_index_url:
        command.extend(["--extra-index-url", extra_index_url])
    command.append(package_spec)
    return command


def planned_commands(
    *,
    temp_root: Path,
    package: str,
    version: str,
    index_url: str,
    extra_index_url: str,
) -> list[list[str]]:
    venv_dir = temp_root / "venv"
    python_exe = venv_python(venv_dir)
    work_dir = temp_root / "work"
    return [
        [sys.executable, "-m", "venv", str(venv_dir)],
        build_install_command(
            python_exe=python_exe,
            package=package,
            version=version,
            index_url=index_url,
            extra_index_url=extra_index_url,
            upgrade_pip=True,
        ),
        build_install_command(
            python_exe=python_exe,
            package=package,
            version=version,
            index_url=index_url,
            extra_index_url=extra_index_url,
        ),
        [str(python_exe), "-m", "jshs.doctor"],
        *[[str(python_exe), str(work_dir / "examples" / script)] for script in EXAMPLE_SCRIPTS],
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Install jshs from a remote package index in a fresh virtual environment and run public examples."
    )
    parser.add_argument("--package", default="jshs", help="Package name to install. Defaults to jshs.")
    parser.add_argument("--version", default="", help="Package version. Defaults to pyproject.toml project.version.")
    parser.add_argument("--index-url", default=DEFAULT_INDEX_URL, help="Primary pip index URL. Defaults to TestPyPI.")
    parser.add_argument(
        "--extra-index-url",
        default=DEFAULT_EXTRA_INDEX_URL,
        help="Extra pip index URL for dependencies. Defaults to PyPI.",
    )
    parser.add_argument("--keep-temp", action="store_true", help="Keep the temporary environment for debugging.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned commands without running them.")
    args = parser.parse_args(argv)

    version = args.version or read_project_version()
    temp_root = Path(tempfile.mkdtemp(prefix="jshs_remote_install_"))
    try:
        commands = planned_commands(
            temp_root=temp_root,
            package=args.package,
            version=version,
            index_url=args.index_url,
            extra_index_url=args.extra_index_url,
        )
        if args.dry_run:
            print(
                json.dumps(
                    {
                        "package": args.package,
                        "version": version,
                        "index_url": args.index_url,
                        "extra_index_url": args.extra_index_url,
                        "commands": commands,
                    },
                    ensure_ascii=True,
                    indent=2,
                )
            )
            return 0
        _run_remote_install(temp_root=temp_root, commands=commands)
    finally:
        if args.keep_temp:
            print(f"[INFO] kept temp dir: {temp_root}")
        else:
            shutil.rmtree(temp_root, ignore_errors=True)
    print(f"[OK] remote install smoke: {args.package}=={version}")
    return 0


def _run_remote_install(*, temp_root: Path, commands: list[list[str]]) -> None:
    work_dir = temp_root / "work"
    examples_dir = work_dir / "examples"
    work_dir.mkdir(parents=True, exist_ok=True)
    for command in commands[:3]:
        subprocess.run(command, check=True)
    shutil.copytree(
        ROOT / "examples",
        examples_dir,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    for command in commands[3:]:
        subprocess.run(command, cwd=str(work_dir), env=env, check=True)


if __name__ == "__main__":
    raise SystemExit(main())
