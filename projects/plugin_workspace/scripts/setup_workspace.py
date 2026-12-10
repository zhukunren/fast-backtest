"""Install the reviewed V1 workspace using the managed interpreter."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1] / "runtime"
RELEASE_FILE = ".jshs-release.json"


def install_workspace(bundle: Path, destination: Path) -> Path:
    release = json.loads((bundle / RELEASE_FILE).read_text(encoding="utf-8"))
    workspace = destination / f"v1-{release['source_commit'][:12]}-{release['plugin_version']}"
    if workspace.exists():
        marker = workspace / RELEASE_FILE
        if not marker.is_file() or json.loads(marker.read_text(encoding="utf-8")) != release:
            raise ValueError(f"Existing directory is not this JSHS release: {workspace}")
        return workspace
    with tempfile.TemporaryDirectory(prefix=".install-", dir=destination) as temporary:
        candidate = Path(temporary) / "workspace"
        shutil.copytree(bundle, candidate)
        candidate.rename(workspace)
    return workspace


def prepare_python(uv: Path, workspace: Path) -> Path:
    venv = workspace / ".venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    command = [str(uv), "--no-config", "--no-progress"]
    env = os.environ.copy()
    env.setdefault("UV_HTTP_TIMEOUT", "180")
    if not python.is_file():
        subprocess.run([*command, "venv", "--python", sys.executable, str(venv)], cwd=workspace, check=True)
    subprocess.run(
        [
            *command,
            "pip",
            "install",
            "--python",
            str(python),
            "--default-index",
            "https://pypi.org/simple",
            "-r",
            "requirements.txt",
            "-c",
            "constraints-ci.txt",
            "--build-constraints",
            "constraints-ci.txt",
        ],
        cwd=workspace,
        env=env,
        check=True,
    )
    return python


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--uv", required=True, type=Path)
    args = parser.parse_args()
    destination = args.destination.resolve()
    os.environ.pop("TUSHARE_TOKEN", None)
    os.environ.pop("TS_TOKEN", None)
    sys.path.insert(0, str(BUNDLE))
    from core.runtime.output_lock import output_run_lock

    with output_run_lock(destination, purpose="jshs_plugin_setup"):
        print("[SETUP] Installing the bundled V1 workspace", flush=True)
        workspace = install_workspace(BUNDLE, destination)
        print("[SETUP] Preparing workspace dependencies", flush=True)
        python = prepare_python(args.uv.resolve(), workspace)
        print("[SETUP] Running the synthetic-price backtest", flush=True)
        subprocess.run(
            [str(python), "-I", "-B", str(Path(__file__).with_name("sample_backtest.py")), str(workspace)],
            cwd=workspace,
            check=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
