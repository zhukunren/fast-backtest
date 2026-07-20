"""Run the frozen Codex authoring-conformance experiment for the paper artifact."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_TASKS = ROOT / "paper" / "control_plane" / "tasks.json"
DEFAULT_SCHEMA = ROOT / "paper" / "control_plane" / "codex_output_schema.json"
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "paper_control_plane" / "llm_conformance"
CONDITIONS = ("minimal_interface", "control_plane_contract")


def _load_tasks(path: Path) -> list[dict[str, str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    tasks = payload.get("tasks") if isinstance(payload, dict) else None
    if not isinstance(tasks, list):
        raise ValueError("task corpus must contain a tasks list")
    normalized = []
    for item in tasks:
        if not isinstance(item, dict) or not str(item.get("id") or "") or not str(item.get("request") or ""):
            raise ValueError("each task requires id and request")
        normalized.append({str(key): str(value) for key, value in item.items()})
    return normalized


def build_prompt(task: dict[str, str], *, condition: str) -> str:
    if condition not in CONDITIONS:
        raise ValueError(f"unsupported condition: {condition}")
    common = f"""Create one Python strategy module for this A-share daily research request:

{task['request']}

Return only the JSON object required by the output schema. The code field must contain plain Python source without Markdown fences. The module must define a STRATEGY_META dictionary and a top-level trade_function(df). Use only information available in the input dataframe. Do not call tools or inspect files."""
    if condition == "minimal_interface":
        return common
    contract = """

Follow this control-plane authoring contract exactly:
- Import pandas if needed and use project helpers preprocess_ohlcv and finalize_signals.
- Start trade_function by preprocessing or copying the input and sorting by trade_date before every rolling, shift, or pct_change operation.
- Never use negative shift/pct_change periods or rolling(center=True).
- Do not import or call filesystem, network, subprocess, database, dynamic-code, config, or environment APIs.
- Do not overwrite input OHLCV fields and do not write standard final signal columns directly; call finalize_signals(df, buy_cond, sell_cond).
- Fill buy_cond and sell_cond nulls with False.
- Produce a numeric score column and ensure every referenced lookback uses past or current rows only.
- STRATEGY_META must contain name, hypothesis, sort_spec, portfolio_num_j, portfolio_num_i, required_fields, universe_assumption, validation, and expected_market_regimes.
- Keep the implementation concise and deterministic.
"""
    return common + contract


def evaluate_code(code: str) -> dict[str, Any]:
    from strategies.code_security import validate_strategy_code_security
    from strategies.static_check import check_strategy_source

    syntax_ok = True
    syntax_error = ""
    try:
        compile(code, "<codex_candidate>", "exec")
    except SyntaxError as exc:
        syntax_ok = False
        syntax_error = str(exc)
    static_report = check_strategy_source(code, path="<codex_candidate>")
    security_ok = True
    security_error = ""
    try:
        validate_strategy_code_security(code, source="<codex_candidate>")
    except ValueError as exc:
        security_ok = False
        security_error = str(exc)
    issue_codes = [
        str(item.get("code") or "")
        for item in static_report.get("issues", [])
        if isinstance(item, dict)
    ]
    return {
        "syntax_ok": syntax_ok,
        "syntax_error": syntax_error,
        "static_contract_ok": bool(static_report.get("ok")),
        "security_ok": security_ok,
        "security_error": security_error,
        "full_conformance": bool(syntax_ok and static_report.get("ok") and security_ok),
        "issue_codes": issue_codes,
        "error_issue_count": sum(
            1
            for item in static_report.get("issues", [])
            if isinstance(item, dict) and item.get("severity") == "error"
        ),
        "warning_issue_count": sum(
            1
            for item in static_report.get("issues", [])
            if isinstance(item, dict) and item.get("severity") == "warning"
        ),
    }


def _codex_command(
    *,
    schema: Path,
    workspace: Path,
    last_message: Path,
    model: str,
) -> list[str]:
    executable = shutil.which("codex.cmd") or shutil.which("codex")
    if not executable:
        raise FileNotFoundError("codex CLI is not available on PATH")
    command = [
        executable,
        "exec",
        "--ephemeral",
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "--ignore-rules",
        "--color",
        "never",
        "--json",
        "--output-schema",
        str(schema.resolve()),
        "--output-last-message",
        str(last_message.resolve()),
        "-C",
        str(workspace.resolve()),
    ]
    if model:
        command.extend(["--model", model])
    command.append("-")
    return command


def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
    try:
        root = psutil.Process(process.pid)
        descendants = root.children(recursive=True)
    except (psutil.Error, OSError):
        descendants = []
    for child in reversed(descendants):
        try:
            child.terminate()
        except psutil.Error:
            pass
    _gone, alive = psutil.wait_procs(descendants, timeout=3)
    for child in alive:
        try:
            child.kill()
        except psutil.Error:
            pass
    try:
        process.kill()
    except OSError:
        pass


def _run_codex(command: list[str], *, prompt: str, timeout_sec: int) -> tuple[int, str, str, bool]:
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )
    try:
        stdout, stderr = process.communicate(
            input=prompt.encode("utf-8"),
            timeout=max(1, int(timeout_sec)),
        )
        return (
            int(process.returncode),
            (stdout or b"").decode("utf-8", errors="replace"),
            (stderr or b"").decode("utf-8", errors="replace"),
            False,
        )
    except subprocess.TimeoutExpired:
        _terminate_process_tree(process)
        stdout, stderr = process.communicate()
        return (
            124,
            (stdout or b"").decode("utf-8", errors="replace"),
            (stderr or b"").decode("utf-8", errors="replace"),
            True,
        )


def run_one(
    *,
    task: dict[str, str],
    condition: str,
    replicate: int,
    output_root: Path,
    schema: Path,
    model: str,
    force: bool,
    timeout_sec: int,
) -> dict[str, Any]:
    run_dir = output_root / condition / task["id"] / f"r{replicate:02d}"
    result_path = run_dir / "result.json"
    if result_path.is_file() and not force:
        cached = json.loads(result_path.read_text(encoding="utf-8"))
        if int(cached.get("returncode", 1)) == 0:
            return cached
    run_dir.mkdir(parents=True, exist_ok=True)
    if force or result_path.is_file():
        for stale_name in ("result.json", "last_message.json", "events.jsonl", "stderr.txt"):
            (run_dir / stale_name).unlink(missing_ok=True)
    workspace = output_root / "_isolated_workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    prompt = build_prompt(task, condition=condition)
    prompt_path = run_dir / "prompt.txt"
    prompt_path.write_text(prompt, encoding="utf-8")
    last_message = run_dir / "last_message.json"
    last_message.unlink(missing_ok=True)
    command = _codex_command(
        schema=schema,
        workspace=workspace,
        last_message=last_message,
        model=model,
    )
    started = time.perf_counter()
    returncode, stdout, stderr, timed_out = _run_codex(
        command,
        prompt=prompt,
        timeout_sec=timeout_sec,
    )
    elapsed = time.perf_counter() - started
    (run_dir / "events.jsonl").write_text(stdout, encoding="utf-8")
    (run_dir / "stderr.txt").write_text(stderr, encoding="utf-8")
    response: dict[str, Any] = {}
    parse_error = ""
    if last_message.is_file():
        try:
            loaded = json.loads(last_message.read_text(encoding="utf-8"))
            response = loaded if isinstance(loaded, dict) else {}
        except (OSError, json.JSONDecodeError) as exc:
            parse_error = str(exc)
    else:
        parse_error = "last_message_missing"
    code = str(response.get("code") or "")
    evaluation = evaluate_code(code) if code else {
        "syntax_ok": False,
        "static_contract_ok": False,
        "security_ok": False,
        "full_conformance": False,
        "issue_codes": [],
        "error_issue_count": 0,
        "warning_issue_count": 0,
    }
    result = {
        "task_id": task["id"],
        "category": task.get("category", ""),
        "condition": condition,
        "replicate": int(replicate),
        "returncode": int(returncode),
        "timed_out": bool(timed_out),
        "elapsed_sec": float(elapsed),
        "parse_error": parse_error,
        "response": response,
        "evaluation": evaluation,
        "command": command[:-1],
        "codex_cli_version": _codex_version(),
        "requested_model": model,
    }
    result_path.write_text(json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    return result


def _codex_version() -> str:
    executable = shutil.which("codex.cmd") or shutil.which("codex")
    if not executable:
        return ""
    completed = subprocess.run(
        [executable, "--version"],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
        timeout=30,
        creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )
    return str(completed.stdout or "").strip()


def aggregate(results: list[dict[str, Any]]) -> dict[str, Any]:
    by_condition: dict[str, dict[str, Any]] = {}
    for condition in CONDITIONS:
        rows = [item for item in results if item.get("condition") == condition]
        total = len(rows)
        by_condition[condition] = {
            "run_count": total,
            "successful_cli_count": sum(int(item.get("returncode", 1)) == 0 for item in rows),
            "syntax_valid_count": sum(bool((item.get("evaluation") or {}).get("syntax_ok")) for item in rows),
            "static_contract_pass_count": sum(
                bool((item.get("evaluation") or {}).get("static_contract_ok")) for item in rows
            ),
            "security_pass_count": sum(bool((item.get("evaluation") or {}).get("security_ok")) for item in rows),
            "full_conformance_count": sum(
                bool((item.get("evaluation") or {}).get("full_conformance")) for item in rows
            ),
            "mean_elapsed_sec": (
                sum(float(item.get("elapsed_sec") or 0.0) for item in rows) / total if total else None
            ),
        }
    return {
        "artifact_type": "codex_conformance_summary",
        "schema_version": 1,
        "planned_conditions": list(CONDITIONS),
        "result_count": len(results),
        "by_condition": by_condition,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument("--condition", action="append", choices=CONDITIONS, default=[])
    parser.add_argument("--task-id", action="append", default=[])
    parser.add_argument("--replicates", type=int, default=3)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--model", default="")
    parser.add_argument("--timeout-sec", type=int, default=180)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    tasks = _load_tasks(Path(args.tasks))
    conditions = list(args.condition or CONDITIONS)
    replicates = max(1, int(args.replicates))
    if args.task_id:
        selected_ids = {str(item) for item in args.task_id}
        tasks = [item for item in tasks if item["id"] in selected_ids]
    if args.pilot:
        tasks = tasks[:1]
        conditions = ["minimal_interface"]
        replicates = 1
    specs = [
        (task, condition, replicate)
        for task in tasks
        for condition in conditions
        for replicate in range(1, replicates + 1)
    ]
    output_root = Path(args.output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, int(args.workers))) as executor:
        futures = {
            executor.submit(
                run_one,
                task=task,
                condition=condition,
                replicate=replicate,
                output_root=output_root,
                schema=Path(args.schema),
                model=str(args.model or ""),
                force=bool(args.force),
                timeout_sec=max(1, int(args.timeout_sec)),
            ): (task["id"], condition, replicate)
            for task, condition, replicate in specs
        }
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            print(
                json.dumps(
                    {
                        "task_id": result["task_id"],
                        "condition": result["condition"],
                        "replicate": result["replicate"],
                        "returncode": result["returncode"],
                        "full_conformance": result["evaluation"]["full_conformance"],
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )
    results.sort(key=lambda item: (str(item["condition"]), str(item["task_id"]), int(item["replicate"])))
    summary = aggregate(results)
    (output_root / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=True, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return 0 if all(int(item.get("returncode", 1)) == 0 for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
