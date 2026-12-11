"""Run the clean-checkout smoke required by the V1 full public edition."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOTS = tuple(str(path) for path in (ROOT, ROOT / "src", ROOT / "projects/factor_research/src"))


def _source_environment() -> dict[str, str]:
    return dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONPATH=os.pathsep.join(SOURCE_ROOTS))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test an exported V1 full public repository.")
    parser.add_argument("--skip-web-build", action="store_true")
    parser.add_argument("--skip-frontend-tests", action="store_true")
    args = parser.parse_args(argv)

    sys.path[:0] = SOURCE_ROOTS
    env = _source_environment()
    _run([sys.executable, "tools/audit_full_public_surface.py"], env=env)
    _run([sys.executable, "-m", "pytest", "tests/test_offline_smoke.py", "tests/backtest/test_basic.py", "-q"], env=env)
    _check_desktop_authoring(env)
    _run([sys.executable, "-m", "compileall", "-q", "src", "config", "data", "strategies", "web"], env=env)

    if not args.skip_web_build:
        _run([_npm(), "ci"], cwd=ROOT / "web" / "frontend", env=env)
        _run([_npm(), "run", "audit:dependencies"], cwd=ROOT / "web" / "frontend", env=env)
        if not args.skip_frontend_tests:
            _run([_npm(), "run", "test:unit"], cwd=ROOT / "web" / "frontend", env=env)
            _run([_npm(), "run", "test:coverage:all"], cwd=ROOT / "web" / "frontend", env=env)
            _run([_npm(), "run", "typecheck"], cwd=ROOT / "web" / "frontend", env=env)
        _run([_npm(), "run", "build"], cwd=ROOT / "web" / "frontend", env=env)

    _check_web_app(require_frontend=not args.skip_web_build)
    print(f"[OK] full public repository smoke: {ROOT}")
    return 0


def _check_desktop_authoring(env: dict[str, str]) -> None:
    from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment

    output_root = ROOT / "output"
    output_root.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="desktop_authoring_", dir=output_root) as work_dir:
        work = Path(work_dir)
        data_dir = work / "data"
        _run(
            [
                sys.executable,
                "tools/update_panel_online.py",
                "--mode",
                "auto",
                "--start-date",
                "20250102",
                "--end-date",
                "20250103",
                "--output",
                str(data_dir / "stock_daily.parquet"),
                "--dry-run",
            ],
            env={key: value for key, value in env.items() if key.upper() not in {"TUSHARE_TOKEN", "TS_TOKEN"}},
        )
        if data_dir.exists():
            raise RuntimeError("TuShare update preview wrote data into the target directory")
        panel_path = data_dir / "panel.parquet"
        materialize_offline_smoke_data(data_dir)
        with offline_smoke_environment(data_dir, panel_path=panel_path):
            _run(
                [
                    sys.executable,
                    "tools/codex_strategy.py",
                    "backtest",
                    "--module",
                    "strategy_library.builtin.offline_smoke",
                    "--allow-outside-generated",
                    "--start-time",
                    "20250102",
                    "--end-time",
                    "20250331",
                    "--panel-path",
                    str(panel_path),
                    "--override",
                    "run.run_mode=curve",
                    "--override",
                    "panel.daily_fields=[]",
                    "--output-dir",
                    str(work / "run"),
                    "--worker-timeout",
                    "120",
                ],
                env=_source_environment(),
            )
        summary = json.loads((work / "run" / "summary.json").read_text(encoding="utf-8"))
        if summary["status"] != "completed" or summary["run_valid"] is not True:
            raise RuntimeError(f"Desktop authoring smoke produced an invalid run: {summary.get('invalid_reasons')}")


def _check_web_app(*, require_frontend: bool) -> None:
    from web.server import app

    client = app.test_client()
    library = client.get("/api/strategies")
    if library.status_code != 200:
        raise RuntimeError(f"Web library endpoint returned HTTP {library.status_code}")
    catalog = library.get_json(silent=True)
    items = catalog.get("items") if isinstance(catalog, dict) else None
    if not isinstance(items, list) or len(items) != 1:
        raise RuntimeError("Web library must expose exactly the full-release smoke strategy")
    item = items[0]
    if not isinstance(item, dict) or item.get("name") != "public_offline_smoke":
        raise RuntimeError("Web library exposed an unexpected release strategy")
    if item.get("description_status") != "verified":
        raise RuntimeError("Web release strategy description is not source-verified")
    health = client.get("/api/strategies/health")
    if health.status_code != 200:
        raise RuntimeError(f"Web health endpoint returned HTTP {health.status_code}")
    frontend = client.get("/")
    expected_frontend_status = 200 if require_frontend else 503
    if frontend.status_code != expected_frontend_status:
        raise RuntimeError(
            f"Web frontend entry returned HTTP {frontend.status_code}; expected {expected_frontend_status}"
        )


def _npm() -> str:
    return "npm.cmd" if os.name == "nt" else "npm"


def _run(command: list[str], *, env: dict[str, str], cwd: Path = ROOT) -> None:
    print(f"[RUN] {' '.join(command)}")
    subprocess.run(command, cwd=str(cwd), env=env, check=True)


if __name__ == "__main__":
    raise SystemExit(main())
