from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from export_public_repo import export_public_repo

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SMOKE_TARGET = ROOT / "output" / "public_repo_smoke"

RUFF_TARGETS = (
    "src/jshs",
    "examples",
    "tests/test_public_api.py",
    "tests/test_public_contracts.py",
    "tests/test_public_release_surface.py",
    "tests/test_documentation_contracts.py",
    "tools/audit_open_source.py",
    "tools/audit_public_hygiene.py",
    "tools/audit_sample_data.py",
    "tools/check_release_version.py",
    "tools/check_release_artifacts.py",
    "tools/export_public_repo.py",
    "tools/smoke_installed_wheel.py",
    "tools/smoke_public_snapshot.py",
    "tools/smoke_remote_install.py",
)

PUBLIC_TESTS = (
    "tests/test_public_api.py",
    "tests/test_public_contracts.py",
    "tests/test_public_release_surface.py",
    "tests/test_documentation_contracts.py",
)

EXAMPLES = (
    "examples/quickstart.py",
    "examples/custom_strategy.py",
    "examples/cross_sectional_rank.py",
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export and verify an independent public repository snapshot.")
    parser.add_argument(
        "--target",
        type=Path,
        default=DEFAULT_SMOKE_TARGET,
        help="Output directory for the snapshot smoke. Defaults to output/public_repo_smoke.",
    )
    parser.add_argument(
        "--editable-install",
        action="store_true",
        help="Also install the snapshot in editable mode before source checks.",
    )
    parser.add_argument(
        "--install-deps",
        action="store_true",
        help="Resolve package dependencies during snapshot install. Defaults to --no-deps for fast CI reuse.",
    )
    parser.add_argument(
        "--skip-installed-wheel-smoke",
        action="store_true",
        help="Skip the final installed-wheel smoke. Intended only for local debugging.",
    )
    args = parser.parse_args(argv)

    target = args.target if args.target.is_absolute() else ROOT / args.target
    target = target.resolve()
    failures = export_public_repo(target=target, clean=True)
    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        return 1

    try:
        run_snapshot_smoke(
            target=target,
            editable_install=args.editable_install,
            install_deps=args.install_deps,
            skip_installed_wheel_smoke=args.skip_installed_wheel_smoke,
        )
    except subprocess.CalledProcessError as exc:
        print(f"[FAIL] public snapshot command exited {exc.returncode}: {' '.join(map(str, exc.cmd))}")
        return exc.returncode

    print(f"[OK] public snapshot smoke: {target}")
    return 0


def run_snapshot_smoke(
    *,
    target: Path,
    editable_install: bool = False,
    install_deps: bool = False,
    skip_installed_wheel_smoke: bool = False,
) -> None:
    env = dict(os.environ)
    env.setdefault("PYTHONUTF8", "1")
    env["PYTHONPATH"] = _prepend_pythonpath(target / "src", env.get("PYTHONPATH"))

    if editable_install:
        install_command = [sys.executable, "-m", "pip", "install", "--no-build-isolation", "-e", "."]
        if not install_deps:
            install_command.insert(5, "--no-deps")
        _run(install_command, cwd=target, env=env)

    _run([sys.executable, "-m", "ruff", "check", *RUFF_TARGETS], cwd=target, env=env)
    _run([sys.executable, "-m", "mypy", "src/jshs"], cwd=target, env=env)
    _run(
        [
            sys.executable,
            "-m",
            "pytest",
            *PUBLIC_TESTS,
            "--cov=src/jshs",
            "--cov-report=term-missing",
            "--cov-fail-under=85",
            "-q",
        ],
        cwd=target,
        env=env,
    )
    _run([sys.executable, "tools/audit_open_source.py"], cwd=target, env=env)
    _run([sys.executable, "tools/audit_public_hygiene.py"], cwd=target, env=env)
    _run([sys.executable, "tools/audit_sample_data.py"], cwd=target, env=env)
    _run([sys.executable, "tools/check_release_version.py"], cwd=target, env=env)
    _run([sys.executable, "tools/export_public_repo.py", "--target", "output/public_repo_nested", "--clean"], cwd=target, env=env)

    for example in EXAMPLES:
        _run([sys.executable, example], cwd=target, env=env)
    _run([sys.executable, "-m", "jshs.doctor"], cwd=target, env=env)
    _run([sys.executable, "-m", "build", "--no-isolation", "--outdir", "dist_public"], cwd=target, env=env)
    _run([sys.executable, "tools/check_release_artifacts.py", "dist_public"], cwd=target, env=env)
    if not skip_installed_wheel_smoke:
        _run([sys.executable, "tools/smoke_installed_wheel.py"], cwd=target, env=env)


def _run(command: list[str], *, cwd: Path, env: dict[str, str]) -> None:
    print(f"[RUN] {cwd}: {' '.join(command)}")
    subprocess.run(command, cwd=str(cwd), env=env, check=True)


def _prepend_pythonpath(path: Path, existing: str | None) -> str:
    if existing:
        return f"{path}{os.pathsep}{existing}"
    return str(path)


if __name__ == "__main__":
    raise SystemExit(main())
