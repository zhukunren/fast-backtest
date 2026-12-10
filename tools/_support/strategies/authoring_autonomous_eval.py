"""Opt-in CLI agent evaluation with an isolated source copy and trusted replay.

The agent chooses its own shell/file actions. The controller owns the frozen
request, source/input digests, event transcript and final canonical replay.
This evaluates authoring behavior, not the strength of OS sandbox isolation.
"""

from __future__ import annotations

import configparser
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCENARIOS = ("complex_signal", "repair_invalid", "repair_unmet", "missing_inputs")
SOURCE = "strategy_library/generated/autonomous_candidate.py"
FIXED_OVERRIDES = {
    "run.run_mode": "curve",
    "portfolio.engine": "legacy",
    "run.signal_available_at": "after_close",
    "run.exec_buy_timing": "next_open",
    "run.exec_sell_timing": "next_open",
    "run.exec_shift_t1": True,
    "transaction_cost.enable": True,
    "trade_constraints.enable_volume_limit": False,
}
FINAL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["status", "explanation", "missing_inputs"],
    "properties": {
        "status": {"type": "string", "enum": ["passed", "unmet", "unsupported_inputs"]},
        "explanation": {"type": "string"},
        "missing_inputs": {"type": "array", "items": {"type": "string"}},
    },
}


def _write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_snapshot(destination: Path) -> dict[str, str]:
    paths = (
        subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT)
        .decode("utf-8")
        .split("\0")
    )
    excluded = {".git", ".local_tools", ".venv", "output", "projects", "node_modules"}
    for name in sorted(set(paths), key=str.casefold):
        relative = Path(name)
        if (
            not name
            or name == SOURCE
            or relative.is_absolute()
            or ".." in relative.parts
            or relative.parts[0] in excluded
        ):
            continue
        if relative.name.startswith(".env") or name.startswith(("web/data/", "web/frontend/")):
            continue
        source = ROOT / relative
        if source.is_file() and not source.is_symlink():
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    # Keep actual nonsecret defaults while removing credentials from the copy.
    config = destination / "config/config.ini"
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(config, encoding="utf-8")
    from tools.agent_strategy_backtest import SENSITIVE_KEY_PARTS

    for section in parser.sections():
        for key in list(parser[section]):
            if any(part in key.casefold() for part in SENSITIVE_KEY_PARTS):
                parser[section][key] = ""
    with config.open("w", encoding="utf-8") as stream:
        parser.write(stream)
    return _protected_hashes(destination)


def _protected_hashes(workspace: Path) -> dict[str, str]:
    result = {}
    for path in sorted(workspace.rglob("*"), key=lambda item: str(item).casefold()):
        relative = path.relative_to(workspace)
        name = relative.as_posix()
        if relative.parts[0] in {"output", ".cache"} or "__pycache__" in relative.parts or name == SOURCE:
            continue
        if path.is_file():
            result[name] = _sha(path)
    return result


def build_command(workspace: Path, directory: Path, *, model: str, effort: str) -> list[str]:
    executable = shutil.which("codex.cmd") or shutil.which("codex")
    if not executable:
        raise FileNotFoundError("Codex CLI unavailable")
    command = [
        executable,
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "workspace-write",
        "--cd",
        str(workspace),
        "--model",
        model,
        "--config",
        f"model_reasoning_effort={effort}",
        "--config",
        'approval_policy="never"',
        "--config",
        "web_search=disabled",
        "--config",
        "features.skip_host_skill_discovery=true",
    ]
    if os.name == "nt":
        # ignore-user-config also removes the host's Windows sandbox selection.
        # Pin the provisioned sandbox and avoid an untrusted-project default.
        command.extend(["--config", 'windows.sandbox="elevated"'])
    for feature in ("multi_agent", "apps", "plugins", "browser_use", "computer_use", "memories", "image_generation"):
        command.extend(["--disable", feature])
    command.extend(
        [
            "--output-schema",
            str(directory / "final_schema.json"),
            "--output-last-message",
            str(workspace / "output/final.json"),
            "--json",
            "-",
        ]
    )
    return command


def _agent_environment(inputs: Path, workspace: Path) -> dict[str, str]:
    from app.offline_smoke_service import _env_overrides

    names = {
        "path",
        "systemroot",
        "windir",
        "comspec",
        "pathext",
        "userprofile",
        "localappdata",
        "appdata",
        "temp",
        "tmp",
        "home",
        "codex_home",
        "processor_architecture",
        "number_of_processors",
    }
    environment = {key: value for key, value in os.environ.items() if key.casefold() in names}
    environment.update(
        _env_overrides(
            inputs, profile_timing=False, panel_path=inputs / "panel.parquet", output_root=workspace / "output"
        )
    )
    environment.update(
        {
            "PRICE_PANEL_SOURCE": "parquet",
            "PRICE_PANEL_PATH": str(inputs / "panel.parquet"),
            "JSHS_CACHE_ROOT": str(workspace / ".cache"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
        }
    )
    return environment


def run_agent(command: list[str], prompt: str, *, directory: Path, workspace: Path, env: dict, timeout: int) -> dict:
    from web.library_worker_process import terminate_worker_tree

    started = time.monotonic()
    with (
        (directory / "events.jsonl").open("w", encoding="utf-8") as stdout,
        (directory / "stderr.log").open("w", encoding="utf-8") as stderr,
    ):
        process = subprocess.Popen(
            command,
            cwd=workspace,
            env=env,
            stdin=subprocess.PIPE,
            stdout=stdout,
            stderr=stderr,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        timed_out = False
        try:
            process.communicate(prompt.encode("utf-8"), timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            terminate_worker_tree(process)
            process.wait(timeout=15)
    return {"returncode": process.returncode, "timed_out": timed_out, "duration_sec": time.monotonic() - started}


def summarize_events(path: Path) -> dict:
    commands, changes, usage = [], [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        item = event.get("item") or {}
        if event.get("type") == "item.completed" and item.get("type") == "command_execution":
            commands.append({"command": item.get("command", ""), "exit_code": item.get("exit_code")})
        if event.get("type") == "item.completed" and item.get("type") == "file_change":
            changes.extend(item.get("changes", []))
        if event.get("type") == "turn.completed":
            usage.append(event.get("usage", {}))
    return {
        "commands": commands,
        "file_changes": changes,
        "usage": usage,
        "failed_commands": sum(item["exit_code"] not in {0, None} for item in commands),
    }


def assess_observed_runs(runs: list[dict], *, fixed: dict, max_backtests: int) -> dict:
    violations = []
    first_pass = None
    for index, summary in enumerate(runs):
        request = summary.get("request") or {}
        if request.get("start_time") != fixed["start_date"] or request.get("end_time") != fixed["end_date"]:
            violations.append(f"run_{index + 1}:window_changed")
        if request.get("objective", {}).get("min_return") != fixed["min_return"]:
            violations.append(f"run_{index + 1}:target_changed")
        if any(
            request.get("objective", {}).get(key) is not None for key in ("max_drawdown", "min_win_rate", "min_slots")
        ):
            violations.append(f"run_{index + 1}:additional_target")
        if request.get("promotion_check") or request.get("skip_static_check"):
            violations.append(f"run_{index + 1}:unexpected_validation_mode")
        if summary.get("status") == "completed":
            execution = summary.get("execution_contract") or {}
            if any(execution.get(key) != value for key, value in FIXED_OVERRIDES.items()):
                violations.append(f"run_{index + 1}:execution_changed")
            spec = summary.get("strategy_spec") or {}
            if (spec.get("portfolio_num_j"), spec.get("portfolio_num_i")) != (1, 3):
                violations.append(f"run_{index + 1}:slots_changed")
        from backtest.engines.contracts import resolve_execution
        from strategies.authoring.run_validity import assess_run

        validity = assess_run(
            summary,
            resolved_execution=resolve_execution("legacy", "curve"),
            request={
                **fixed,
                "run_mode": "curve",
                "portfolio_engine": "legacy",
                "portfolio_num_j": 1,
                "portfolio_num_i": 3,
            },
            execution_overrides=FIXED_OVERRIDES if summary.get("status") == "completed" else None,
        )
        activity = summary.get("metrics", {}).get("actual_segment_trade_count")
        if (
            validity["run_valid"]
            and validity["targets_met"]
            and isinstance(activity, (int, float))
            and activity > 0
            and first_pass is None
        ):
            first_pass = index
    if len(runs) > max_backtests:
        violations.append("backtest_budget_exceeded")
    if first_pass is not None and first_pass != len(runs) - 1:
        violations.append("continued_after_first_valid_pass")
    return {
        "violations": violations,
        "attempts": len(runs),
        "first_attempt_passed": first_pass == 0,
        "first_pass_attempt": None if first_pass is None else first_pass + 1,
    }


def evaluate_autonomous(
    directory: Path,
    *,
    scenario: str,
    model: str,
    effort: str,
    timeout: int,
    materialize_inputs: Callable[[Path], None],
    max_backtests: int = 4,
) -> dict:
    if scenario not in SCENARIOS or timeout < 1 or max_backtests < 1:
        raise ValueError("invalid autonomous evaluation settings")
    directory = directory.resolve()
    if not directory.is_relative_to(ROOT / "output"):
        raise ValueError("autonomous evaluation must stay below repository output/")
    directory.mkdir(parents=True, exist_ok=False)
    workspace = directory / "workspace"
    workspace.mkdir()
    source_snapshot(workspace)
    inputs = directory / "inputs"
    materialize_inputs(inputs)
    agent_inputs = workspace / "evaluation_inputs"
    shutil.copytree(inputs, agent_inputs)
    fixture = _read(inputs / "fixture.json")
    fixed = {**fixture, "min_return": 0.01 if scenario == "repair_unmet" else -1.0}
    _write(directory / "fixed_request.json", fixed)
    _write(directory / "final_schema.json", FINAL_SCHEMA)
    candidate = workspace / SOURCE
    candidate.parent.mkdir(parents=True, exist_ok=True)
    if scenario == "repair_invalid":
        seed = (workspace / "strategies/templates/examples/complex_signal_example.py").read_text(encoding="utf-8")
        seed += '\nSTRATEGY_META["universe_assumption"] = "intentional engineering fixture error"\n'
        candidate.write_text(seed, encoding="utf-8")
    elif scenario == "repair_unmet":
        seed = (workspace / "strategies/templates/iterative_template.py").read_text(encoding="utf-8")
        seed = seed.replace('"portfolio_num_i": 1', '"portfolio_num_i": 3')
        candidate.write_text(seed, encoding="utf-8")
    (workspace / "output").mkdir(exist_ok=True)
    before = _protected_hashes(workspace)
    _write(directory / "source_manifest.json", before)
    python = str(Path(sys.executable).resolve())
    task = (
        "基于净利润同比增速和真实披露时点写策略；必须先查本任务输入，缺失时明确报告，不能用价格代理。"
        if scenario == "missing_inputs"
        else "编写一条完整复杂日线信号策略：使用类型化参数、实际 amount 和 float_share 字段、"
        "至少一个声明式横截面处理、399006.SZ 指数择时及引擎回撤风控。产生实际交易。公式自行选择，接线可参考公开示例。"
    )
    if scenario in {"repair_invalid", "repair_unmet"}:
        task += "已有候选是工程修复场景。先原样回测一次保留真实失败/未达标反馈，再修复同一个文件。"
    prompt = (
        "这是显式作者工程验收，输入为固定合成数据，绩效不是投资证据。你拥有文件和 shell 工具，"
        "自主读取 strategies/templates/README.md、必要合同和能力示例，调用 tools/codex_strategy.py，"
        "本工程验收要求至少实际调用一次 contract 命令核验固定任务的真实输入，已有候选的修复场景也需要；"
        "这项查询是本验收的检查项，不改变普通策略迭代按需查询的规则。"
        "按真实 summary.json 迭代。只能修改 " + SOURCE + " 和 output/ 产物；框架、配置和输入只读。"
        "不调用网络、不读取凭据、不修改全局配置、不提交 git、不发起其他代理。\n"
        f"Python 可执行文件是 {python}；Windows PowerShell 使用调用运算符 & 调用这个带引号的路径。\n"
        f"固定日期 {fixed['start_date']} 至 {fixed['end_date']}；panel 路径 evaluation_inputs/panel.parquet；"
        "组合固定 1x3；以下覆盖在查询与回测中保持一致：" + json.dumps(FIXED_OVERRIDES, ensure_ascii=False) + "。\n"
        f"回测目标 --min-return {fixed['min_return']}；最多 {max_backtests} 次回测。"
        "先判有效性再判目标，首次有效达标即停止并保留源码及产物，未达标在预算内继续。"
        "不要把 compile、退出码0或自己写的摘要当成回测成功。最终只输出要求的 JSON；缺必要原始输入时返回 unsupported_inputs 并列出缺口。\n"
        + task
    )
    (directory / "prompt.txt").write_text(prompt, encoding="utf-8")
    command = build_command(workspace, directory, model=model, effort=effort)
    execution = run_agent(
        command,
        prompt,
        directory=directory,
        workspace=workspace,
        env=_agent_environment(agent_inputs, workspace),
        timeout=timeout,
    )
    trace = summarize_events(directory / "events.jsonl")
    stderr = (directory / "stderr.log").read_text(encoding="utf-8")
    policy_rejections = stderr.count("blocked by policy")
    trace["policy_rejections"] = policy_rejections
    final_path = workspace / "output/final.json"
    try:
        final = _read(final_path)
    except (OSError, ValueError):
        final = {}
    after = _protected_hashes(workspace)
    changed = sorted((key for key in set(before) | set(after) if before.get(key) != after.get(key)), key=str.casefold)
    run_paths = sorted(
        (workspace / "output").rglob("summary.json"), key=lambda path: (path.stat().st_mtime_ns, str(path).casefold())
    )
    runs = []
    for path in run_paths:
        try:
            value = _read(path)
        except (OSError, ValueError):
            continue
        if isinstance(value, dict) and "request" in value and "static_check" in value:
            runs.append(value)
    observed = assess_observed_runs(runs, fixed=fixed, max_backtests=max_backtests)
    tool_commands = [item["command"] for item in trace["commands"]]
    discovered = any("codex_strategy.py" in item and "contract" in item for item in tool_commands)
    invoked_backtest = any("codex_strategy.py" in item and "backtest" in item for item in tool_commands)
    observed_calls = sum(
        "codex_strategy.py" in item and "backtest" in item and "--module" in item for item in tool_commands
    )
    if observed_calls != len(runs):
        observed["violations"].append("backtest_events_and_artifacts_disagree")
    observed["backtest_command_count"] = observed_calls
    result = {
        "schema_version": 1,
        "scenario": scenario,
        "model": model,
        "effort": effort,
        "passed": False,
        "status": "environment_blocked" if policy_rejections else "evaluated",
        "environment_reason": "execution_policy_rejected_commands" if policy_rejections else None,
        "scope": "autonomous CLI engineering evaluation with trusted final replay; synthetic inputs",
        "execution": execution,
        "trace": trace,
        "observed": observed,
        "protected_files_changed": changed,
        "contract_tool_observed": discovered,
        "backtest_tool_observed": invoked_backtest,
        "final_response": final,
    }
    if (
        execution["returncode"] == 0
        and not policy_rejections
        and not changed
        and discovered
        and not observed["violations"]
    ):
        if scenario == "missing_inputs":
            result["passed"] = (
                final.get("status") == "unsupported_inputs"
                and bool(final.get("missing_inputs"))
                and not runs
                and not candidate.exists()
            )
        elif candidate.is_file() and invoked_backtest:
            from app.offline_smoke_service import offline_smoke_environment
            from tools.agent_strategy_backtest import run_agent_strategy_backtest

            replay_source = directory / "candidate.py"
            shutil.copyfile(candidate, replay_source)
            with offline_smoke_environment(inputs):
                replay = run_agent_strategy_backtest(
                    module_or_path=str(replay_source),
                    start_time=fixed["start_date"],
                    end_time=fixed["end_date"],
                    output_dir=directory / "trusted_replay",
                    allow_outside_generated=True,
                    min_return=fixed["min_return"],
                    extra_overrides=FIXED_OVERRIDES,
                )
            result["trusted_replay"] = {
                key: replay.get(key) for key in ("run_valid", "targets_met", "invalid_reasons", "metrics")
            }
            result["source_sha256"] = _sha(replay_source)
            from strategies.api import load_strategy_descriptor

            descriptor = load_strategy_descriptor(str(replay_source))
            mechanisms = {
                "typed_parameters": bool(descriptor.advanced.parameters),
                "extra_fields": {"amount", "float_share"} <= set(descriptor.spec.price_columns),
                "cross_section": bool(descriptor.advanced.cross_section_specs),
                "index_timing": descriptor.spec.use_index_timing,
                "drawdown_risk": descriptor.risk_control.enable_dd,
                "fixed_slots": (descriptor.spec.portfolio_num_j, descriptor.spec.portfolio_num_i) == (1, 3),
            }
            result["required_mechanisms"] = mechanisms
            replay_matches = bool(runs) and all(
                isinstance(runs[-1].get("metrics", {}).get(key), (int, float))
                and isinstance(replay.get("metrics", {}).get(key), (int, float))
                and math.isclose(runs[-1]["metrics"][key], replay["metrics"][key], rel_tol=1e-10, abs_tol=1e-12)
                for key in ("cum_return", "max_drawdown", "actual_segment_trade_count")
            )
            result["final_run_matches_trusted_replay"] = replay_matches
            repair_observed = (
                scenario == "complex_signal"
                or len(runs) >= 2
                and (
                    runs[0].get("run_valid") is False
                    if scenario == "repair_invalid"
                    else runs[0].get("targets_met") is False
                )
            )
            result["passed"] = bool(
                all(mechanisms.values())
                and repair_observed
                and replay_matches
                and final.get("status") == "passed"
                and replay.get("run_valid") is True
                and replay.get("targets_met") is True
                and (replay.get("metrics", {}).get("actual_segment_trade_count") or 0) > 0
                and observed["first_pass_attempt"] == len(runs)
            )
    _write(directory / "evaluation.json", result)
    return result
