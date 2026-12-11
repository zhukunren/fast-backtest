"""Isolated copies of the actual working tree, including uncommitted source."""

from __future__ import annotations

import ast
import json
import os
import shlex
import shutil
import stat
import subprocess
from pathlib import Path
from pprint import pformat
from typing import TYPE_CHECKING

from web.domains.codex.execution.process_environment import checkout_python
from web.domains.codex.requests.contract import PROFILE_FIELDS, authoring_template, request_execution, single_template
from web.http.security import redact_ini_secrets

if TYPE_CHECKING:
    from backtest.engines.contracts import ResolvedExecution
    from web.strategies.execution_plan import StrategyExecutionPlan


def read_task_file(path: Path, workspace: Path, limit: int = 500000) -> str:
    if path.is_symlink() or not path.resolve().is_relative_to(workspace.resolve()):
        raise ValueError("任务文件不能指向工作区外部")
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("任务交付必须是普通文件")
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError("任务文件超过大小限制")
    return content.decode("utf-8")


def write_task_json(path: Path, payload: dict, workspace: Path) -> None:
    if path.is_symlink() or not path.parent.resolve().is_relative_to(workspace.resolve()):
        raise ValueError("任务文件不能指向工作区外部")
    temporary = path.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
    temporary.replace(path)


def initialize_repository(workspace: Path) -> None:
    """Keep git commands inside the snapshot instead of discovering its parent."""
    if (workspace / ".git").exists():
        return
    subprocess.run(["git", "init", "-q", str(workspace)], check=True, capture_output=True)
    (workspace / ".git/info/exclude").write_text("/.venv\n/.codex-task/\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=workspace, check=True, capture_output=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Codex Workspace",
            "-c",
            "user.email=workspace@localhost",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "Project snapshot",
        ],
        cwd=workspace,
        check=True,
        capture_output=True,
    )


def initial_strategy_source(
    root: Path, source_name: str, request: dict, *, execution: ResolvedExecution | None = None
) -> str:
    """Use the maintained interface and bind only server-owned task settings."""
    execution = request_execution(request) if execution is None else execution
    template = authoring_template(request, execution=execution)
    source = (root / template).read_text(encoding="utf-8") if template else single_template()
    node = next(
        node
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "STRATEGY_META" for target in node.targets)
    )
    meta = ast.literal_eval(node.value)
    meta["name"] = Path(source_name).stem
    if execution.uses_strategy_weights:
        meta["feature_scope"] = "stock"
        meta.pop("validation", None)
        meta["hypothesis"] = "待实现用户要求；当前仅为接口骨架。"
        meta["portfolio_construction"].update(
            {key: request[key] for key in ("target_exposure", "max_positions", "rebalance_frequency")}
        )
        # The reference's prose describes a fixed 30% allocation, not this task.
        description = next(
            item
            for item in ast.parse(source).body
            if isinstance(item, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "STRATEGY_DESCRIPTION" for target in item.targets)
        )
        lines = source.splitlines(keepends=True)
        lines[description.lineno - 1 : description.end_lineno] = ["STRATEGY_DESCRIPTION = {}\n"]
        source = "".join(lines)
    else:
        for key in ("portfolio_num_j", "portfolio_num_i"):
            meta[key] = 1 if request.get("run_mode") == "single" else request[key]
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1 : node.end_lineno] = ["STRATEGY_META = " + pformat(meta, sort_dicts=False) + "\n"]
    return "".join(lines)


def seed_task_files(
    workspace: Path, source_name: str, request: dict, *, execution: ResolvedExecution | None = None
) -> None:
    """Pre-fill file structure; blank descriptions must still fail validation."""
    if Path(source_name).name != source_name or not source_name.endswith(".py"):
        raise ValueError("策略文件名必须是当前 generated 目录内的 Python 文件")
    source = workspace / "strategy_library/generated" / source_name
    if source.exists():
        read_task_file(source, workspace)
    else:
        content = initial_strategy_source(workspace, source_name, request, execution=execution)
        with source.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
    description = workspace / ".codex-task/strategy_description.json"
    if description.exists():
        read_task_file(description, workspace)
    else:
        payload = {
            "profile": dict.fromkeys(PROFILE_FIELDS, ""),
            "runtime": {},
            "buy": [],
            "sell": [],
            "indicators": [{"name": "", "formula": ""}],
            "investor_explanation": {
                side: {"summary": "", "groups": [{"title": "", "items": [{"title": "", "description": ""}]}]}
                for side in ("buy", "sell")
            },
        }
        with description.open("x", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)


def _backtest_command(root: Path) -> str:
    script = ".codex-task/backtest.py"
    executable = str(checkout_python(root))
    if os.name == "nt":
        return "& '" + executable.replace("'", "''") + "' '" + script + "'"
    return shlex.join((executable, script))


def prepare_workspace(
    root: Path,
    run_root: Path,
    source_name: str,
    request: dict,
    timeout: int,
    *,
    execution_plan: StrategyExecutionPlan | None = None,
) -> Path:
    root = root.resolve()
    workspace = run_root / "workspace"
    marker = workspace / ".codex-task" / "task.json"
    backtest_command = _backtest_command(root)
    if marker.is_file():
        task = json.loads(read_task_file(marker, workspace))
        if task.get("backtest_command") != backtest_command:
            task["backtest_command"] = backtest_command
            write_task_json(marker, task, workspace)
        # Refresh only the host-owned submission command on resume. Preserve
        # the agent's strategy, diagnostics, source snapshot and thread state.
        command = workspace / ".codex-task/backtest.py"
        descriptor = os.open(command, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write((root / "web/domains/codex/execution/agent_cli.py").read_text(encoding="utf-8"))
        initialize_repository(workspace)
        return workspace
    if execution_plan is None:
        execution = request_execution(request)
    else:
        execution_plan.require_request(request)
        execution = execution_plan.execution
    workspace.mkdir(parents=True, exist_ok=True)
    paths = (
        subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root)
        .decode()
        .split("\0")
    )
    user_file = os.environ.get("WEB_CODEX_USERS_FILE", "").strip()
    private_paths = {(root / "config/users.json").resolve()}
    if user_file:
        private_paths.add(Path(user_file).resolve())
    for name in sorted(set(paths), key=str.casefold):
        relative = Path(name)
        if not name or relative.is_absolute() or ".." in relative.parts:
            continue
        if relative.parts[0] in {".git", ".local_tools", ".venv", "output"}:
            continue
        if name.startswith("web/data/") or relative.name.startswith(".env"):
            continue
        source, destination = root / relative, workspace / relative
        resolved = source.resolve()
        if (
            resolved in private_paths
            or not resolved.is_relative_to(root)
            or source.is_symlink()
            or not source.is_file()
        ):
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        if relative.as_posix().casefold() == "config/config.ini":
            destination.write_text(redact_ini_secrets(source.read_text(encoding="utf-8-sig")), encoding="utf-8")
        else:
            shutil.copyfile(source, destination)
    control = workspace / ".codex-task"
    for directory in ("requests", "responses", "runs"):
        (control / directory).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / "web/domains/codex/execution/agent_cli.py", control / "backtest.py")
    (workspace / "strategy_library/generated").mkdir(parents=True, exist_ok=True)
    seed_task_files(workspace, source_name, request, execution=execution)
    write_task_json(
        marker,
        {
            "source": "strategy_library/generated/" + source_name,
            "description": ".codex-task/strategy_description.json",
            "template": authoring_template(request, execution=execution),
            "backtest_command": backtest_command,
            "request": request,
            "command_timeout_sec": timeout,
        },
        workspace,
    )
    initialize_repository(workspace)
    return workspace
