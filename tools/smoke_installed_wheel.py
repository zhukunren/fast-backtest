from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_SCRIPTS = ("quickstart.py", "custom_strategy.py", "cross_sectional_rank.py")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install a built jshs wheel and run public smoke checks.")
    parser.add_argument("wheel", nargs="?", help="Path to a jshs wheel. Defaults to the newest dist/*.whl.")
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep the temporary virtual environment for debugging.",
    )
    args = parser.parse_args(argv)

    wheel = _resolve_wheel(args.wheel)
    temp_root = Path(tempfile.mkdtemp(prefix="jshs_wheel_smoke_"))
    try:
        _run_smoke(wheel, temp_root)
    finally:
        if args.keep_temp:
            print(f"[INFO] kept temp dir: {temp_root}")
        else:
            shutil.rmtree(temp_root, ignore_errors=True)
    return 0


def _resolve_wheel(raw: str | None) -> Path:
    if raw:
        wheel = Path(raw)
    else:
        wheels = sorted(
            [wheel for directory in ("dist_public", "dist") for wheel in (ROOT / directory).glob("jshs-*.whl")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not wheels:
            raise SystemExit("No wheel provided and no dist_public/dist jshs wheel found. Run `python -m build` first.")
        wheel = wheels[0]
    wheel = wheel.resolve()
    if not wheel.is_file():
        raise SystemExit(f"Wheel not found: {wheel}")
    return wheel


def _run_smoke(wheel: Path, temp_root: Path) -> None:
    install_dir = temp_root / "site"
    work_dir = temp_root / "work"
    examples_dir = work_dir / "examples"
    local_wheel = temp_root / wheel.name
    shutil.copy2(wheel, local_wheel)

    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"

    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-index",
            "--no-deps",
            "--target",
            str(install_dir),
            str(local_wheel),
        ],
        check=True,
        env=env,
    )
    env["PYTHONPATH"] = str(install_dir)

    subprocess.run([sys.executable, "-m", "jshs.doctor"], check=True, env=env)
    subprocess.run(
        [sys.executable, "-c", "import jshs; print('[OK] installed jshs', jshs.__version__, jshs.__file__)"],
        check=True,
        env=env,
    )

    shutil.copytree(
        ROOT / "examples",
        examples_dir,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    for script in EXAMPLE_SCRIPTS:
        subprocess.run([sys.executable, str(examples_dir / script)], cwd=str(work_dir), check=True, env=env)
        print(f"[OK] example: {script}")


if __name__ == "__main__":
    raise SystemExit(main())
