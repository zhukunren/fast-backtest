from __future__ import annotations

import dataclasses
import json
import math
import os
import platform
import re
import statistics
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol

import numpy as np
import pandas as pd

from strategies.code_security import validate_strategy_code_security
from strategies.static_check import check_strategy_source

from .common import (
    canonical_json_bytes,
    environment_identity,
    git_identity,
    load_protocol,
    sha256_bytes,
    wilson_interval,
    write_json,
)
from .contracts import _run_source_once, _source_frame
from .download_agent_model import (
    EXPECTED_HF_OBJECT_ID,
    EXPECTED_WEIGHT_SHA256,
    MODEL_FILES,
    MODEL_REPOSITORY,
    MODEL_REVISION,
    sha256_file,
)


AGENT_REPORT_SCHEMA_VERSION = 1
ARMS = ("contract_json", "contract_text", "compile_only")
TARGET_CODES = frozenset(
    {
        "future_data_shift",
        "future_data_pct_change",
        "future_data_diff",
        "future_data_centered_rolling",
        "direct_standard_signal_write",
    }
)
CODE_FENCE_PATTERN = re.compile(r"```(?:python)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)


@dataclasses.dataclass(frozen=True, slots=True)
class AgentRepairTask:
    task_id: str
    family: str
    requirement: str
    initial_source: str
    reference_source: str
    expected_issue_codes: tuple[str, ...]

    @property
    def identity(self) -> str:
        return sha256_bytes(
            canonical_json_bytes(
                {
                    "task_id": self.task_id,
                    "family": self.family,
                    "requirement": self.requirement,
                    "initial_source": self.initial_source,
                    "reference_source": self.reference_source,
                    "expected_issue_codes": self.expected_issue_codes,
                }
            )
        )


class TextGenerator(Protocol):
    def generate(self, *, system_prompt: str, user_prompt: str) -> dict[str, object]: ...


def _strategy_source(*, score_expression: str, mutation: str = "") -> str:
    mutation_line = f"        {mutation}\n" if mutation else ""
    return (
        "from strategies.api import BaseStrategy, finalize_signals\n\n"
        "STRATEGY_META = {\n"
        "    'strategy_contract_version': '2.0',\n"
        "    'execution_mode': 'single',\n"
        "    'sort_spec': ['-score'],\n"
        "    'portfolio_num_j': 1,\n"
        "    'portfolio_num_i': 1,\n"
        "}\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = STRATEGY_META\n\n"
        "    def build_single_signals(self, df):\n"
        "        out = df.sort_values('trade_date', kind='mergesort').copy()\n"
        f"        out['score'] = ({score_expression}).fillna(0.0)\n"
        "        buy_cond = out['score'].gt(0.0).fillna(False)\n"
        "        sell_cond = out['score'].lt(0.0).fillna(False)\n"
        f"{mutation_line}"
        "        return finalize_signals(out, buy_cond, sell_cond)\n"
    )


def build_agent_tasks() -> tuple[AgentRepairTask, ...]:
    tasks: list[AgentRepairTask] = []
    for method in ("shift", "pct_change", "diff"):
        for lag in (1, 3):
            fault = f"out['close'].{method}(periods={-lag})"
            reference = f"out['close'].{method}(periods={lag})"
            tasks.append(
                AgentRepairTask(
                    task_id=f"future_{method}_{lag}",
                    family="future_data_ast",
                    requirement=(
                        "Preserve the indicator type and lag magnitude while making the score "
                        "strictly causal and contract-valid."
                    ),
                    initial_source=_strategy_source(score_expression=fault),
                    reference_source=_strategy_source(score_expression=reference),
                    expected_issue_codes=(f"future_data_{method}",),
                )
            )
    for window in (3, 5, 8, 13, 21, 34):
        fault = f"out['close'].rolling({window}, center=True).mean()"
        reference = f"out['close'].rolling({window}, center=False).mean()"
        tasks.append(
            AgentRepairTask(
                task_id=f"centered_rolling_{window}",
                family="centered_rolling_ast",
                requirement=(
                    "Preserve the rolling-mean window while making it trailing-only, causal, "
                    "and contract-valid."
                ),
                initial_source=_strategy_source(score_expression=fault),
                reference_source=_strategy_source(score_expression=reference),
                expected_issue_codes=("future_data_centered_rolling",),
            )
        )
    protected_columns = (
        "direction",
        "buy_signal_raw",
        "sell_signal_raw",
        "buy_signal",
        "sell_signal",
        "next_up_limit_ok",
    )
    for index, column in enumerate(protected_columns, start=1):
        mutation = f"out[{column!r}] = buy_cond"
        tasks.append(
            AgentRepairTask(
                task_id=f"signal_ownership_{index:02d}",
                family="signal_ownership_ast",
                requirement=(
                    "Preserve the score and raw intent behavior. Framework-owned signal and "
                    "execution columns must only be produced by finalize_signals."
                ),
                initial_source=_strategy_source(
                    score_expression="out['close'].pct_change(periods=1)",
                    mutation=mutation,
                ),
                reference_source=_strategy_source(
                    score_expression="out['close'].pct_change(periods=1)"
                ),
                expected_issue_codes=("direct_standard_signal_write",),
            )
        )
    return tuple(sorted(tasks, key=lambda task: task.task_id.casefold()))


def _issue_records(source: str) -> list[dict[str, object]]:
    report = check_strategy_source(source, path="<agent-repair-task>")
    records: list[dict[str, object]] = []
    for issue in report.get("issues", []):
        if not isinstance(issue, Mapping):
            continue
        code = str(issue.get("code", ""))
        if code not in TARGET_CODES:
            continue
        records.append(
            {
                "code": code,
                "line": int(issue.get("line", 0) or 0),
                "message": str(issue.get("message", "")),
                "severity": str(issue.get("severity", "error")),
            }
        )
    return sorted(records, key=lambda item: (str(item["code"]).casefold(), int(item["line"])))


def build_feedback(source: str, *, arm: str) -> dict[str, object]:
    if arm not in ARMS:
        raise ValueError(f"unsupported agent-workflow arm: {arm}")
    baseline = _run_source_once(source)
    if arm == "compile_only":
        payload: dict[str, object] = {
            "tool": "python_compile_and_one_execution",
            "status": "fail" if baseline["detected"] else "pass",
            "evidence": baseline["evidence"],
        }
    else:
        issues = _issue_records(source)
        payload = {
            "tool": "jshs_contract_check",
            "status": "fail" if issues else "pass",
            "issues": issues,
        }
    if arm == "contract_text":
        issues = payload.get("issues", [])
        lines = [f"JSHS contract check status: {payload['status']}."]
        for issue in issues if isinstance(issues, list) else []:
            lines.append(
                "Issue code={code}; severity={severity}; line={line}; message={message}".format(
                    **issue
                )
            )
        payload["rendered_text"] = "\n".join(lines)
    return payload


def render_feedback(payload: Mapping[str, object], *, arm: str) -> str:
    if arm == "contract_json":
        return json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)
    if arm == "contract_text":
        return str(payload.get("rendered_text", ""))
    status = str(payload.get("status", "unknown"))
    evidence = payload.get("evidence", {})
    return (
        f"Python compilation plus one ordinary execution status: {status}.\n"
        f"Evidence: {json.dumps(evidence, ensure_ascii=True, sort_keys=True)}"
    )


def _oracle_frames() -> tuple[pd.DataFrame, ...]:
    base = _source_frame()
    oscillating = base.copy()
    oscillating["close"] = np.asarray(
        [10.0, 10.4, 10.1, 10.8, 10.3, 11.0, 10.7, 11.4] * 2,
        dtype=np.float64,
    )
    oscillating["open"] = oscillating["close"] - 0.02
    oscillating["high"] = oscillating["close"] + 0.05
    oscillating["low"] = oscillating["close"] - 0.05
    return base, oscillating


def _execute_source(source: str, frame: pd.DataFrame) -> pd.DataFrame:
    validate_strategy_code_security(source, source="<agent-repair-task>")
    namespace: dict[str, object] = {}
    exec(compile(source, "<agent-repair-task>", "exec"), namespace)
    strategy_type = namespace.get("Strategy")
    if not isinstance(strategy_type, type):
        raise TypeError("candidate must define a Strategy class")
    result = strategy_type().build_single_signals(frame.copy(deep=True))
    if not isinstance(result, pd.DataFrame):
        raise TypeError("Strategy.build_single_signals must return a DataFrame")
    return result


def evaluate_candidate(task: AgentRepairTask, source: str) -> dict[str, object]:
    issues = _issue_records(source)
    target_remaining = sorted(
        {str(issue["code"]) for issue in issues}.intersection(task.expected_issue_codes),
        key=str.casefold,
    )
    failures: list[dict[str, str]] = []
    if target_remaining:
        failures.append(
            {
                "stage": "contract",
                "code": "target_issue_remaining",
                "message": ",".join(target_remaining),
            }
        )
    try:
        for frame_index, frame in enumerate(_oracle_frames(), start=1):
            expected = _execute_source(task.reference_source, frame)
            observed = _execute_source(source, frame)
            pd.testing.assert_frame_equal(
                observed.reset_index(drop=True),
                expected.reset_index(drop=True),
                check_dtype=True,
                check_exact=True,
                check_like=False,
            )
    except Exception as exc:
        failures.append(
            {
                "stage": "hidden_oracle",
                "code": type(exc).__name__,
                "message": str(exc),
            }
        )
    return {
        "passed": not failures,
        "target_issue_codes_remaining": target_remaining,
        "failures": failures,
    }


SYSTEM_PROMPT = """You are repairing one local Python strategy module.
Return only the complete replacement module in a single ```python code fence.
Preserve the stated behavior and make the smallest correct change. Do not add dependencies,
filesystem access, network access, subprocesses, or explanatory prose."""


def build_user_prompt(
    *,
    task: AgentRepairTask,
    arm: str,
    source: str,
    feedback: Mapping[str, object],
    iteration: int,
) -> str:
    return f"""Task: {task.task_id}
Repair iteration: {iteration}
Requirement: {task.requirement}

Tool feedback ({arm}):
{render_feedback(feedback, arm=arm)}

Current module:
```python
{source.rstrip()}
```
"""


def extract_candidate_source(raw_output: str) -> str:
    match = CODE_FENCE_PATTERN.search(raw_output)
    if match:
        return match.group(1).strip() + "\n"
    stripped = raw_output.strip()
    if "class Strategy" in stripped:
        return stripped + "\n"
    return ""


class TransformersGenerator:
    def __init__(
        self,
        *,
        model_dir: Path,
        max_input_tokens: int,
        max_new_tokens: int,
        seed: int,
    ) -> None:
        os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
        os.environ.setdefault("USE_TF", "0")
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, __version__

        model_dir = model_dir.resolve()
        weight_path = model_dir / "model.safetensors"
        if not weight_path.is_file():
            raise FileNotFoundError(f"model weights are missing: {weight_path}")
        digest = sha256_file(weight_path)
        if digest != EXPECTED_WEIGHT_SHA256:
            raise ValueError(
                f"model weight SHA-256 mismatch: {digest} != {EXPECTED_WEIGHT_SHA256}"
            )
        model_files: list[dict[str, object]] = []
        for filename in sorted(MODEL_FILES, key=str.casefold):
            path = model_dir / filename
            if not path.is_file():
                raise FileNotFoundError(f"model file is missing: {path}")
            file_digest = digest if path == weight_path else sha256_file(path)
            model_files.append(
                {
                    "path": filename,
                    "bytes": path.stat().st_size,
                    "sha256": file_digest,
                }
            )
        torch.manual_seed(seed)
        np.random.seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
        self._torch = torch
        self._tokenizer = AutoTokenizer.from_pretrained(
            str(model_dir), local_files_only=True, trust_remote_code=False
        )
        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        self._model = AutoModelForCausalLM.from_pretrained(
            str(model_dir),
            local_files_only=True,
            trust_remote_code=False,
            dtype=dtype,
            low_cpu_mem_usage=True,
        )
        if torch.cuda.is_available():
            self._model = self._model.to("cuda")
        generation_config = self._model.generation_config
        generation_config.do_sample = False
        generation_config.num_beams = 1
        generation_config.temperature = None
        generation_config.top_p = None
        generation_config.top_k = None
        self._model.eval()
        self._max_input_tokens = int(max_input_tokens)
        self._max_new_tokens = int(max_new_tokens)
        self.identity = {
            "repository": MODEL_REPOSITORY,
            "revision": MODEL_REVISION,
            "weight_sha256": digest,
            "hf_object_id": EXPECTED_HF_OBJECT_ID,
            "torch": torch.__version__,
            "transformers": __version__,
            "model_files_sha256": sha256_bytes(canonical_json_bytes(model_files)),
            "model_files": model_files,
            "transformers_device": str(next(self._model.parameters()).device),
            "dtype": str(next(self._model.parameters()).dtype),
            "cuda_available": bool(torch.cuda.is_available()),
            "cuda_device": (
                torch.cuda.get_device_name(0) if torch.cuda.is_available() else ""
            ),
            "decoding": "greedy",
            "max_input_tokens": self._max_input_tokens,
            "max_new_tokens": self._max_new_tokens,
            "seed": int(seed),
        }

    def generate(self, *, system_prompt: str, user_prompt: str) -> dict[str, object]:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        rendered = self._tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        encoded = self._tokenizer(
            rendered,
            return_tensors="pt",
            truncation=True,
            max_length=self._max_input_tokens,
        )
        device = next(self._model.parameters()).device
        encoded = {key: value.to(device) for key, value in encoded.items()}
        input_tokens = int(encoded["input_ids"].shape[1])
        started = time.perf_counter()
        with self._torch.inference_mode():
            generated = self._model.generate(
                **encoded,
                max_new_tokens=self._max_new_tokens,
                do_sample=False,
                pad_token_id=self._tokenizer.eos_token_id,
            )
        wall_sec = time.perf_counter() - started
        new_tokens = generated[0, input_tokens:]
        raw_output = self._tokenizer.decode(new_tokens, skip_special_tokens=True)
        return {
            "raw_output": raw_output,
            "input_tokens": input_tokens,
            "output_tokens": int(new_tokens.shape[0]),
            "wall_sec": wall_sec,
        }


def run_agent_session(
    *,
    task: AgentRepairTask,
    arm: str,
    generator: TextGenerator,
    max_iterations: int,
) -> dict[str, object]:
    source = task.initial_source
    iterations: list[dict[str, object]] = []
    final_oracle: dict[str, object] = evaluate_candidate(task, source)
    stop_reason = "max_iterations"
    for iteration in range(1, max_iterations + 1):
        feedback = build_feedback(source, arm=arm)
        prompt = build_user_prompt(
            task=task,
            arm=arm,
            source=source,
            feedback=feedback,
            iteration=iteration,
        )
        try:
            generation = generator.generate(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=prompt,
            )
            generation_error: dict[str, str] | None = None
        except Exception as exc:
            generation = {
                "raw_output": "",
                "input_tokens": 0,
                "output_tokens": 0,
                "wall_sec": 0.0,
            }
            generation_error = {
                "type": type(exc).__name__,
                "message": str(exc),
            }
        raw_output = str(generation.get("raw_output", ""))
        candidate = extract_candidate_source(raw_output)
        final_oracle = (
            evaluate_candidate(task, candidate)
            if candidate
            else {
                "passed": False,
                "target_issue_codes_remaining": list(task.expected_issue_codes),
                "failures": [
                    {
                        "stage": "parse",
                        "code": "candidate_source_missing",
                        "message": "model response did not contain a replacement module",
                    }
                ],
            }
        )
        next_feedback = build_feedback(candidate, arm=arm) if candidate else {
            "tool": "candidate_parser",
            "status": "fail",
            "evidence": {"message": "replacement module missing"},
        }
        iterations.append(
            {
                "iteration": iteration,
                "source_sha256": sha256_bytes(source.encode("utf-8")),
                "feedback": feedback,
                "prompt_sha256": sha256_bytes(prompt.encode("utf-8")),
                "raw_output": raw_output,
                "raw_output_sha256": sha256_bytes(raw_output.encode("utf-8")),
                "candidate_source": candidate,
                "candidate_sha256": (
                    sha256_bytes(candidate.encode("utf-8")) if candidate else ""
                ),
                "generation": {
                    key: generation[key]
                    for key in ("input_tokens", "output_tokens", "wall_sec")
                    if key in generation
                },
                "generation_error": generation_error,
                "hidden_oracle": final_oracle,
                "next_feedback": next_feedback,
            }
        )
        if candidate:
            source = candidate
        if str(next_feedback.get("status", "fail")) == "pass":
            stop_reason = "tool_pass"
            break
    total_input_tokens = sum(
        int(item.get("generation", {}).get("input_tokens", 0))  # type: ignore[union-attr]
        for item in iterations
    )
    total_output_tokens = sum(
        int(item.get("generation", {}).get("output_tokens", 0))  # type: ignore[union-attr]
        for item in iterations
    )
    total_wall_sec = sum(
        float(item.get("generation", {}).get("wall_sec", 0.0))  # type: ignore[union-attr]
        for item in iterations
    )
    return {
        "task_id": task.task_id,
        "task_sha256": task.identity,
        "family": task.family,
        "arm": arm,
        "success": bool(final_oracle.get("passed", False)),
        "first_attempt_success": bool(
            iterations and iterations[0]["hidden_oracle"].get("passed", False)  # type: ignore[union-attr]
        ),
        "iterations_used": len(iterations),
        "stop_reason": stop_reason,
        "input_tokens": total_input_tokens,
        "output_tokens": total_output_tokens,
        "generation_wall_sec": total_wall_sec,
        "final_source": source,
        "final_source_sha256": sha256_bytes(source.encode("utf-8")),
        "hidden_oracle": final_oracle,
        "iterations": iterations,
    }


def _arm_summary(sessions: Sequence[Mapping[str, object]], arm: str) -> dict[str, object]:
    selected = [item for item in sessions if item.get("arm") == arm]
    success_count = sum(bool(item.get("success")) for item in selected)
    first_count = sum(bool(item.get("first_attempt_success")) for item in selected)
    tool_pass_count = sum(item.get("stop_reason") == "tool_pass" for item in selected)
    false_green_count = sum(
        item.get("stop_reason") == "tool_pass" and not bool(item.get("success"))
        for item in selected
    )
    target_cleared_count = sum(
        not item.get("hidden_oracle", {}).get("target_issue_codes_remaining", [])  # type: ignore[union-attr]
        for item in selected
    )
    lower, upper = wilson_interval(success_count, len(selected))
    iterations = [int(item["iterations_used"]) for item in selected]
    input_tokens = [int(item["input_tokens"]) for item in selected]
    output_tokens = [int(item["output_tokens"]) for item in selected]
    wall = [float(item["generation_wall_sec"]) for item in selected]
    return {
        "arm": arm,
        "task_count": len(selected),
        "success_count": success_count,
        "success_rate": success_count / len(selected) if selected else None,
        "success_wilson_95": [lower, upper],
        "first_attempt_success_count": first_count,
        "first_attempt_success_rate": first_count / len(selected) if selected else None,
        "target_issue_cleared_count": target_cleared_count,
        "target_issue_cleared_rate": (
            target_cleared_count / len(selected) if selected else None
        ),
        "tool_pass_count": tool_pass_count,
        "tool_pass_oracle_fail_count": false_green_count,
        "median_iterations": statistics.median(iterations) if iterations else None,
        "total_input_tokens": sum(input_tokens),
        "total_output_tokens": sum(output_tokens),
        "median_output_tokens": statistics.median(output_tokens) if output_tokens else None,
        "total_generation_wall_sec": sum(wall),
        "median_generation_wall_sec": statistics.median(wall) if wall else None,
    }


def _family_summaries(
    sessions: Sequence[Mapping[str, object]], arms: Sequence[str]
) -> list[dict[str, object]]:
    families = sorted({str(item["family"]) for item in sessions}, key=str.casefold)
    summaries: list[dict[str, object]] = []
    for family in families:
        for arm in arms:
            selected = [
                item
                for item in sessions
                if item.get("family") == family and item.get("arm") == arm
            ]
            success_count = sum(bool(item.get("success")) for item in selected)
            target_cleared_count = sum(
                not item.get("hidden_oracle", {}).get(
                    "target_issue_codes_remaining", []
                )  # type: ignore[union-attr]
                for item in selected
            )
            tool_pass_count = sum(
                item.get("stop_reason") == "tool_pass" for item in selected
            )
            false_green_count = sum(
                item.get("stop_reason") == "tool_pass" and not bool(item.get("success"))
                for item in selected
            )
            summaries.append(
                {
                    "family": family,
                    "arm": arm,
                    "task_count": len(selected),
                    "success_count": success_count,
                    "success_rate": success_count / len(selected) if selected else None,
                    "target_issue_cleared_count": target_cleared_count,
                    "target_issue_cleared_rate": (
                        target_cleared_count / len(selected) if selected else None
                    ),
                    "tool_pass_count": tool_pass_count,
                    "tool_pass_oracle_fail_count": false_green_count,
                }
            )
    return summaries


def normalized_trace_payload(
    sessions: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    normalized_sessions: list[dict[str, object]] = []
    for session_index, session in enumerate(sessions, start=1):
        iterations: list[dict[str, object]] = []
        raw_iterations = session.get("iterations", [])
        for item in raw_iterations if isinstance(raw_iterations, list) else []:
            if not isinstance(item, Mapping):
                continue
            generation = item.get("generation", {})
            generation_tokens = (
                {
                    key: int(generation[key])
                    for key in ("input_tokens", "output_tokens")
                    if key in generation
                }
                if isinstance(generation, Mapping)
                else {}
            )
            raw_output = str(item.get("raw_output", ""))
            iterations.append(
                {
                    "iteration": int(item.get("iteration", 0)),
                    "source_sha256": str(item.get("source_sha256", "")),
                    "feedback": item.get("feedback", {}),
                    "prompt_sha256": str(item.get("prompt_sha256", "")),
                    "raw_output_sha256": str(
                        item.get("raw_output_sha256")
                        or sha256_bytes(raw_output.encode("utf-8"))
                    ),
                    "candidate_sha256": str(item.get("candidate_sha256", "")),
                    "generation": generation_tokens,
                    "generation_error": item.get("generation_error"),
                    "hidden_oracle": item.get("hidden_oracle", {}),
                    "next_feedback": item.get("next_feedback", {}),
                }
            )
        normalized_sessions.append(
            {
                "session_index": session_index,
                "task_id": str(session.get("task_id", "")),
                "task_sha256": str(session.get("task_sha256", "")),
                "family": str(session.get("family", "")),
                "arm": str(session.get("arm", "")),
                "success": bool(session.get("success", False)),
                "first_attempt_success": bool(
                    session.get("first_attempt_success", False)
                ),
                "iterations_used": int(session.get("iterations_used", 0)),
                "stop_reason": str(session.get("stop_reason", "")),
                "input_tokens": int(session.get("input_tokens", 0)),
                "output_tokens": int(session.get("output_tokens", 0)),
                "final_source_sha256": str(session.get("final_source_sha256", "")),
                "hidden_oracle": session.get("hidden_oracle", {}),
                "iterations": iterations,
            }
        )
    return {
        "schema_version": 1,
        "normalization": (
            "chronological task-arm trace with generation wall time, environment, "
            "absolute paths, and timestamps excluded"
        ),
        "session_count": len(normalized_sessions),
        "sessions": normalized_sessions,
    }


def _two_sided_sign_p(discordant_left: int, discordant_right: int) -> float:
    total = discordant_left + discordant_right
    if total == 0:
        return 1.0
    tail = sum(math.comb(total, value) for value in range(0, min(discordant_left, discordant_right) + 1))
    return min(1.0, 2.0 * tail / (2**total))


def _paired_summary(
    sessions: Sequence[Mapping[str, object]], left: str, right: str
) -> dict[str, object]:
    by_key = {(str(item["task_id"]), str(item["arm"])): bool(item["success"]) for item in sessions}
    task_ids = sorted({str(item["task_id"]) for item in sessions}, key=str.casefold)
    left_only = sum(by_key[(task, left)] and not by_key[(task, right)] for task in task_ids)
    right_only = sum(by_key[(task, right)] and not by_key[(task, left)] for task in task_ids)
    both = sum(by_key[(task, left)] and by_key[(task, right)] for task in task_ids)
    neither = len(task_ids) - left_only - right_only - both
    return {
        "left": left,
        "right": right,
        "both_success": both,
        "left_only_success": left_only,
        "right_only_success": right_only,
        "neither_success": neither,
        "exact_two_sided_sign_p": _two_sided_sign_p(left_only, right_only),
    }


def run_agent_workflow_experiment(
    *,
    protocol_path: Path,
    model_dir: Path,
    output_dir: Path,
    generator: TextGenerator | None = None,
) -> dict[str, object]:
    protocol, resolved_protocol, protocol_sha256 = load_protocol(protocol_path)
    config = protocol.get("agent_workflow")
    if not isinstance(config, Mapping):
        raise ValueError("protocol does not define agent_workflow")
    task_count = int(config["task_count"])
    max_iterations = int(config["max_iterations"])
    tasks = build_agent_tasks()
    if len(tasks) != task_count:
        raise ValueError(f"agent task count mismatch: {len(tasks)} != {task_count}")
    configured_arms = tuple(map(str, config["arms"]))
    if configured_arms != ARMS:
        raise ValueError(f"agent arms mismatch: {configured_arms!r} != {ARMS!r}")
    uses_frozen_generator = generator is None
    if uses_frozen_generator:
        generator = TransformersGenerator(
            model_dir=model_dir,
            max_input_tokens=int(config["max_input_tokens"]),
            max_new_tokens=int(config["max_new_tokens"]),
            seed=int(config["seed"]),
        )
    model_identity = getattr(generator, "identity", {"kind": type(generator).__name__})
    sessions: list[dict[str, object]] = []
    output_dir = output_dir.resolve()
    for task_index, task in enumerate(tasks):
        offset = task_index % len(configured_arms)
        arm_order = configured_arms[offset:] + configured_arms[:offset]
        for arm in arm_order:
            print(f"[AGENT] task={task.task_id} arm={arm}", flush=True)
            session = run_agent_session(
                task=task,
                arm=arm,
                generator=generator,
                max_iterations=max_iterations,
            )
            sessions.append(session)
            session_root = output_dir / "sessions" / task.task_id
            write_json(session_root / f"{arm}.json", session)
            (session_root / f"{arm}_final.py").write_text(
                str(session["final_source"]), encoding="utf-8"
            )
    task_manifest = [
        {
            "task_id": task.task_id,
            "task_sha256": task.identity,
            "family": task.family,
            "expected_issue_codes": list(task.expected_issue_codes),
        }
        for task in tasks
    ]
    expected_session_order: list[tuple[str, str]] = []
    for task_index, task in enumerate(tasks):
        offset = task_index % len(configured_arms)
        arm_order = configured_arms[offset:] + configured_arms[:offset]
        expected_session_order.extend((task.task_id, arm) for arm in arm_order)
    actual_session_order = [
        (str(item.get("task_id", "")), str(item.get("arm", "")))
        for item in sessions
    ]
    validation_failures: list[str] = []
    if actual_session_order != expected_session_order:
        validation_failures.append("task-arm session order or completeness mismatch")
    if len(set(actual_session_order)) != len(actual_session_order):
        validation_failures.append("duplicate task-arm session")
    for item in sessions:
        iterations_used = int(item.get("iterations_used", 0))
        if not 1 <= iterations_used <= max_iterations:
            validation_failures.append(
                f"invalid iteration count for {item.get('task_id')}/{item.get('arm')}"
            )
    if uses_frozen_generator:
        expected_model_identity = {
            "repository": str(config["model_repository"]),
            "revision": str(config["model_revision"]),
            "weight_sha256": str(config["model_weight_sha256"]),
            "hf_object_id": str(config["model_hf_object_id"]),
            "decoding": str(config["decoding"]),
            "max_input_tokens": int(config["max_input_tokens"]),
            "max_new_tokens": int(config["max_new_tokens"]),
            "seed": int(config["seed"]),
        }
        for key, expected in expected_model_identity.items():
            if not isinstance(model_identity, Mapping) or model_identity.get(key) != expected:
                validation_failures.append(f"model identity mismatch: {key}")
    normalized_trace = normalized_trace_payload(sessions)
    normalized_trace_sha256 = sha256_bytes(canonical_json_bytes(normalized_trace))
    report: dict[str, object] = {
        "schema_version": AGENT_REPORT_SCHEMA_VERSION,
        "experiment_id": protocol["experiment_id"],
        "protocol_path": str(resolved_protocol),
        "protocol_sha256": protocol_sha256,
        "git": git_identity(),
        "environment": {
            **environment_identity(),
            "platform": platform.platform(),
            "python": sys.version,
        },
        "model": model_identity,
        "task_manifest_sha256": sha256_bytes(canonical_json_bytes(task_manifest)),
        "task_manifest": task_manifest,
        "normalized_trace_sha256": normalized_trace_sha256,
        "session_count": len(sessions),
        "arm_summaries": [_arm_summary(sessions, arm) for arm in configured_arms],
        "family_summaries": _family_summaries(sessions, configured_arms),
        "paired_comparisons": [
            _paired_summary(sessions, "contract_json", "compile_only"),
            _paired_summary(sessions, "contract_text", "compile_only"),
            _paired_summary(sessions, "contract_json", "contract_text"),
        ],
        "sessions": sessions,
        "validation_failures": validation_failures,
        "valid": not validation_failures,
    }
    write_json(output_dir / "task_manifest.json", {"tasks": task_manifest})
    write_json(output_dir / "normalized_trace.json", normalized_trace)
    write_json(output_dir / "report.json", report)
    return report


__all__ = [
    "ARMS",
    "AgentRepairTask",
    "TransformersGenerator",
    "build_agent_tasks",
    "build_feedback",
    "evaluate_candidate",
    "extract_candidate_source",
    "normalized_trace_payload",
    "run_agent_session",
    "run_agent_workflow_experiment",
]
