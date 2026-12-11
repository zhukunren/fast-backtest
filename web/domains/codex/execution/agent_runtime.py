"""External filesystem isolation for Linux hosts that cannot run bubblewrap."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def task_codex_home(host_home: Path, workspace: Path) -> Path:
    """Keep runtime writes and session history separate from the host account."""
    home = workspace.parent / "codex-state"
    home.mkdir(mode=0o700, exist_ok=True)
    home.chmod(0o700)
    for source in sorted(host_home.glob("*.toml"), key=lambda p: p.name):
        if source.is_file() and not (home / source.name).exists():
            shutil.copyfile(source, home / source.name)
            (home / source.name).chmod(0o600)
    auth = host_home / "auth.json"
    if auth.is_file() and not (home / "auth.json").exists():
        shutil.copyfile(auth, home / "auth.json")
        (home / "auth.json").chmod(0o600)
    if os.name == "posix":
        for name in ("AGENTS.md", "skills", "plugins", "rules", "hooks"):
            source, target = host_home / name, home / name
            if source.exists() and not target.exists() and not target.is_symlink():
                target.symlink_to(source, target_is_directory=source.is_dir())
    return home


def systemd_command(command: list[str], *, workspace: Path, home: Path, unit: str, memory: int) -> list[str]:
    """The entire worker/tool tree is read-only outside its task directories."""
    if os.name != "posix" or not Path("/run/systemd/system").is_dir():
        raise RuntimeError("systemd 项目沙箱需要 Linux systemd 服务环境")
    return [
        "sudo",
        "-n",
        "systemd-run",
        "--quiet",
        "--wait",
        "--pipe",
        "--collect",
        "--service-type=exec",
        "--unit=" + unit,
        "--uid=" + str(os.getuid()),
        "--working-directory=" + str(Path(__file__).resolve().parents[4]),
        "--property=ProtectSystem=strict",
        "--property=ProtectHome=read-only",
        "--property=ReadWritePaths=" + str(workspace) + " " + str(home),
        "--property=PrivateTmp=yes",
        "--property=NoNewPrivileges=yes",
        "--property=ProtectKernelTunables=yes",
        "--property=ProtectControlGroups=yes",
        "--property=RestrictSUIDSGID=yes",
        "--property=RestrictNamespaces=yes",
        "--property=InaccessiblePaths=-/run/systemd/private -/run/dbus/system_bus_socket",
        "--property=KillMode=control-group",
        "--property=TimeoutStopSec=5",
        "--property=MemoryMax=" + str(memory),
        "--property=RuntimeMaxSec=86460",
        "--setenv=PATH",
        "--setenv=HOME",
        "--setenv=LANG",
        "--setenv=PYTHONDONTWRITEBYTECODE=1",
        "--",
        *command,
    ]


def stop_unit(unit: str) -> None:
    subprocess.run(
        ["sudo", "-n", "systemctl", "stop", unit],
        timeout=15,
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
