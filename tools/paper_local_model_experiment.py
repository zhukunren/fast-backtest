"""Run the frozen Q3 experiment with an identifiable local model checkpoint."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from tools import paper_model_checkpoint_manifest as checkpoint_manifests
from tools import paper_q3_experiment as q3
from tools import paper_runtime_conformance as runtime_conformance


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "paper_control_plane" / "q3_conformance"
CONFIRMATION_ARMS = (*q3.ONE_SHOT_ARMS, q3.REPAIR_ARM)


class TextGenerator(Protocol):
    def generate(self, prompt: str, *, seed: int) -> tuple[str, dict[str, Any]]:
        """Return generated text and non-sensitive generation metadata."""


@dataclass(frozen=True)
class GenerationSettings:
    max_new_tokens: int = 1400
    temperature: float = 0.2
    top_p: float = 0.95

    def __post_init__(self) -> None:
        self.as_manifest_payload()

    def as_manifest_payload(self) -> dict[str, Any]:
        return checkpoint_manifests.decoding_settings_payload(
            max_new_tokens=self.max_new_tokens,
            temperature=self.temperature,
            top_p=self.top_p,
        )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _stable_seed(*parts: object) -> int:
    digest = hashlib.sha256("|".join(str(part) for part in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") & 0x7FFFFFFF


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(dict(value), ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def parse_structured_response(text: str) -> tuple[dict[str, str], str]:
    """Extract the first exact three-field response object without code salvage."""
    raw = str(text or "").strip()
    decoder = json.JSONDecoder()
    candidates: list[Any] = []
    try:
        candidates.append(json.loads(raw))
    except json.JSONDecodeError:
        for index, char in enumerate(raw):
            if char != "{":
                continue
            try:
                value, _end = decoder.raw_decode(raw[index:])
            except json.JSONDecodeError:
                continue
            candidates.append(value)
    required = ("strategy_name", "hypothesis", "code")
    for value in candidates:
        if not isinstance(value, dict) or set(value) != set(required):
            continue
        if all(isinstance(value[key], str) and value[key].strip() for key in required):
            return {key: str(value[key]) for key in required}, ""
    return {}, "no_exact_strategy_response_object"


def diagnostics_from_report(report: Mapping[str, Any]) -> list[dict[str, str]]:
    diagnostics: list[dict[str, str]] = []
    input_error = report.get("input_error")
    if isinstance(input_error, Mapping):
        diagnostics.append(
            {
                "code": "invalid_model_response",
                "message": str(input_error.get("message") or input_error.get("type") or "invalid response"),
            }
        )
    static = report.get("static")
    if isinstance(static, Mapping):
        domain = static.get("domain_static_report")
        if isinstance(domain, Mapping):
            issues = domain.get("issues")
            if isinstance(issues, list):
                for issue in issues:
                    if isinstance(issue, Mapping) and str(issue.get("severity")) == "error":
                        diagnostics.append(
                            {
                                "code": str(issue.get("code") or "static_error"),
                                "message": str(issue.get("message") or ""),
                            }
                        )
        if not bool(static.get("syntax_ok", False)):
            diagnostics.append({"code": "syntax_error", "message": str(static.get("syntax_error") or "")})
        if not bool(static.get("security_ok", False)):
            diagnostics.append({"code": "security_error", "message": str(static.get("security_error") or "")})
    runtime = report.get("runtime")
    checks = runtime.get("checks") if isinstance(runtime, Mapping) else None
    if isinstance(checks, Mapping):
        for name in sorted(checks, key=str.casefold):
            check = checks[name]
            if not isinstance(check, Mapping) or bool(check.get("passed")):
                continue
            error = check.get("error")
            if isinstance(error, Mapping):
                detail = str(error.get("message") or error.get("type") or "")
            else:
                detail = str(check.get("reason") or check.get("detail") or "")
            diagnostics.append({"code": f"runtime_{name}", "message": detail})
    unique = {
        (item["code"], item["message"]): item
        for item in diagnostics
        if item["code"] or item["message"]
    }
    return [unique[key] for key in sorted(unique, key=lambda item: (item[0].casefold(), item[1].casefold()))]


class TransformersGenerator:
    """Thin, deterministic-per-cell adapter over a local Transformers checkpoint."""

    def __init__(self, model_path: Path, *, settings: GenerationSettings) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self._torch = torch
        self.settings = settings
        self.model_path = Path(model_path).resolve()
        if not self.model_path.is_dir():
            raise FileNotFoundError(f"local model directory does not exist: {self.model_path}")
        self.tokenizer = AutoTokenizer.from_pretrained(
            self.model_path,
            local_files_only=True,
            trust_remote_code=False,
        )
        self.model = AutoModelForCausalLM.from_pretrained(
            self.model_path,
            local_files_only=True,
            trust_remote_code=False,
            torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
            device_map="auto",
            low_cpu_mem_usage=True,
        )
        self.model.eval()

    def generate(self, prompt: str, *, seed: int) -> tuple[str, dict[str, Any]]:
        torch = self._torch
        torch.manual_seed(int(seed))
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(int(seed))
        messages = [
            {
                "role": "system",
                "content": "You are a precise Python strategy-module author. Follow the requested output format exactly.",
            },
            {"role": "user", "content": prompt},
        ]
        rendered = self.tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )
        inputs = self.tokenizer(rendered, return_tensors="pt")
        device = next(self.model.parameters()).device
        inputs = {key: value.to(device) for key, value in inputs.items()}
        started = time.perf_counter()
        with torch.inference_mode():
            output = self.model.generate(
                **inputs,
                do_sample=True,
                temperature=float(self.settings.temperature),
                top_p=float(self.settings.top_p),
                max_new_tokens=int(self.settings.max_new_tokens),
                pad_token_id=self.tokenizer.pad_token_id or self.tokenizer.eos_token_id,
                eos_token_id=self.tokenizer.eos_token_id,
            )
        elapsed = time.perf_counter() - started
        generated = output[0, inputs["input_ids"].shape[1] :]
        text = self.tokenizer.decode(generated, skip_special_tokens=True)
        return text, {
            "elapsed_sec": elapsed,
            "input_tokens": int(inputs["input_ids"].shape[1]),
            "output_tokens": int(generated.shape[0]),
            "seed": int(seed),
            "do_sample": True,
            "temperature": float(self.settings.temperature),
            "top_p": float(self.settings.top_p),
            "max_new_tokens": int(self.settings.max_new_tokens),
        }


def _failed_runtime_report(message: str, *, source: str = "") -> dict[str, Any]:
    return {
        "artifact_type": "paper_strategy_runtime_conformance",
        "schema_version": runtime_conformance.SCHEMA_VERSION,
        "endpoint": "diagnostic",
        "source_sha256": _sha256_bytes(source.encode("utf-8")),
        "input_error": {"type": "StructuredResponseError", "message": message},
        "static": {"accepted": False},
        "runtime": {
            "attempted": False,
            "endpoint": "diagnostic",
            "endpoint_passed": False,
            "passed": False,
            "checks": {},
            "endpoints": {},
        },
        "endpoint_passed": False,
        "passed": False,
    }


def _evaluate_diagnostic_source(source: str) -> dict[str, Any]:
    return runtime_conformance.evaluate_source(source, endpoint="diagnostic")


def _evaluate_confirmation_source(source: str) -> dict[str, Any]:
    return runtime_conformance.evaluate_source(source, endpoint="confirmation")


def run_generation_attempt(
    *,
    attempt_dir: Path,
    prompt: str,
    seed: int,
    generator: TextGenerator,
    model_id: str,
    model_manifest_sha256: str,
    evaluator: Callable[[str], dict[str, Any]] = _evaluate_diagnostic_source,
) -> dict[str, Any]:
    if attempt_dir.exists():
        raise q3.ExperimentContractError(f"attempt directory already exists: {attempt_dir}")
    attempt_dir.mkdir(parents=True)
    prompt_bytes = prompt.encode("utf-8")
    (attempt_dir / "prompt.txt").write_bytes(prompt_bytes)
    started_at = _utc_now()
    started = time.perf_counter()
    generation_error = ""
    raw_text = ""
    generation_metadata: dict[str, Any] = {}
    try:
        raw_text, generation_metadata = generator.generate(prompt, seed=int(seed))
    except BaseException as exc:
        generation_error = f"{type(exc).__name__}: {exc}"
    elapsed = time.perf_counter() - started
    finished_at = _utc_now()
    raw_bytes = raw_text.encode("utf-8")
    (attempt_dir / "raw_response.txt").write_bytes(raw_bytes)
    response, parse_error = parse_structured_response(raw_text) if not generation_error else ({}, generation_error)
    code = str(response.get("code") or "")
    raw_report: Any = None
    report_binding_errors: list[str] = []
    if code:
        try:
            raw_report = evaluator(code)
        except BaseException as exc:
            report_binding_errors.append(f"diagnostic evaluator failed: {type(exc).__name__}: {exc}")
        if not isinstance(raw_report, Mapping):
            if not report_binding_errors:
                report_binding_errors.append(
                    f"diagnostic evaluator returned {type(raw_report).__name__}, expected object"
                )
        else:
            if raw_report.get("endpoint") != "diagnostic":
                report_binding_errors.append("diagnostic report endpoint is not diagnostic")
            if str(raw_report.get("source_sha256") or "") != _sha256_bytes(code.encode("utf-8")):
                report_binding_errors.append("diagnostic report source hash differs from response")
        report = (
            _failed_runtime_report("; ".join(report_binding_errors), source=code)
            if report_binding_errors
            else dict(raw_report)
        )
    else:
        report = _failed_runtime_report(parse_error, source=code)
    usable = bool(response and not parse_error)
    result = {
        "artifact_type": "q3_local_model_attempt",
        "schema_version": 1,
        "started_at_utc": started_at,
        "finished_at_utc": finished_at,
        "elapsed_sec": elapsed,
        "seed": int(seed),
        "model_id": str(model_id),
        "model_manifest_sha256": str(model_manifest_sha256),
        "prompt_sha256": _sha256_bytes(prompt_bytes),
        "raw_response_sha256": _sha256_bytes(raw_bytes),
        "parse_error": parse_error,
        "generation_error": generation_error,
        "usable_response": usable,
        "response": response,
        "diagnostic_report": report,
        "diagnostic_report_binding_errors": report_binding_errors,
        "untrusted_diagnostic_report": (
            dict(raw_report) if report_binding_errors and isinstance(raw_report, Mapping) else None
        ),
        "generation": generation_metadata,
    }
    _write_json(attempt_dir / "attempt.json", result)
    return result


def _load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise q3.ExperimentContractError(f"JSON artifact must be an object: {path}")
    return value


def _run_one_shot_cell(
    *,
    cell_dir: Path,
    prompt: str,
    seed: int,
    generator: TextGenerator,
    model_id: str,
    model_manifest_sha256: str,
    evaluator: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    terminal_path = cell_dir / "cell.json"
    if terminal_path.is_file():
        return _load_json(terminal_path)
    if cell_dir.exists() and any(cell_dir.iterdir()):
        raise q3.ExperimentContractError(f"incomplete local cell requires manual audit: {cell_dir}")
    attempt = run_generation_attempt(
        attempt_dir=cell_dir / "attempts" / "a01",
        prompt=prompt,
        seed=seed,
        generator=generator,
        model_id=model_id,
        model_manifest_sha256=model_manifest_sha256,
        evaluator=evaluator,
    )
    terminal = {
        "artifact_type": "q3_local_model_cell",
        "schema_version": 1,
        "attempt_count": 1,
        "first_attempt_usable": bool(attempt["usable_response"]),
        "usable_terminal_record": bool(attempt["usable_response"]),
        "response": attempt["response"],
        "diagnostic_report": attempt["diagnostic_report"],
        "source_sha256": _sha256_bytes(str(attempt["response"].get("code") or "").encode("utf-8")),
        "attempt_sha256": q3._sha256_file(cell_dir / "attempts" / "a01" / "attempt.json"),
    }
    _write_json(terminal_path, terminal)
    return terminal


def run_one_shot_schedule(
    *,
    blocks: list[q3.Block],
    tasks: list[dict[str, str]],
    output_root: Path,
    model_id: str,
    model_manifest_sha256: str,
    generator: TextGenerator,
    evaluator: Callable[[str], dict[str, Any]] = _evaluate_diagnostic_source,
) -> list[dict[str, Any]]:
    task_by_id = {task["id"]: task for task in tasks}
    rows: list[dict[str, Any]] = []
    for block in blocks:
        task = task_by_id[block.task_id]
        for arm in block.order:
            seed = _stable_seed(model_manifest_sha256, block.task_id, block.replicate, arm)
            cell_dir = q3._cell_dir(
                output_root,
                model_id=model_id,
                arm=arm,
                task_id=block.task_id,
                replicate=block.replicate,
            )
            terminal = _run_one_shot_cell(
                cell_dir=cell_dir,
                prompt=q3.build_prompt(task, arm=arm),
                seed=seed,
                generator=generator,
                model_id=model_id,
                model_manifest_sha256=model_manifest_sha256,
                evaluator=evaluator,
            )
            row = {
                "sequence": block.sequence,
                "block_id": block.block_id,
                "task_id": block.task_id,
                "replicate": block.replicate,
                "arm": arm,
                "usable": bool(terminal["usable_terminal_record"]),
                "diagnostic_passed": bool((terminal.get("diagnostic_report") or {}).get("passed")),
            }
            rows.append(row)
            print(json.dumps(row, ensure_ascii=True, sort_keys=True), flush=True)
    return rows


def run_bounded_repairs(
    *,
    blocks: list[q3.Block],
    tasks: list[dict[str, str]],
    output_root: Path,
    model_id: str,
    model_manifest_sha256: str,
    generator: TextGenerator,
    maximum_repairs: int = 2,
    evaluator: Callable[[str], dict[str, Any]] = _evaluate_diagnostic_source,
) -> list[dict[str, Any]]:
    task_by_id = {task["id"]: task for task in tasks}
    rows: list[dict[str, Any]] = []
    for block in blocks:
        initial_dir = q3._cell_dir(
            output_root,
            model_id=model_id,
            arm="contract_one_shot",
            task_id=block.task_id,
            replicate=block.replicate,
        )
        initial = _load_json(initial_dir / "cell.json")
        repair_dir = q3._cell_dir(
            output_root,
            model_id=model_id,
            arm=q3.REPAIR_ARM,
            task_id=block.task_id,
            replicate=block.replicate,
        )
        terminal_path = repair_dir / "cell.json"
        if terminal_path.is_file():
            terminal = _load_json(terminal_path)
        else:
            if repair_dir.exists() and any(repair_dir.iterdir()):
                raise q3.ExperimentContractError(f"incomplete repair cell requires manual audit: {repair_dir}")
            source = str((initial.get("response") or {}).get("code") or "")
            report = initial.get("diagnostic_report") or _failed_runtime_report(
                "initial source unavailable",
                source=source,
            )
            chain: list[dict[str, Any]] = []
            if source and not bool(report.get("passed")):
                for repair_number in range(1, max(0, int(maximum_repairs)) + 1):
                    prompt = q3.build_repair_prompt(
                        task_by_id[block.task_id],
                        source=source,
                        diagnostics=diagnostics_from_report(report),
                        repair_number=repair_number,
                    )
                    seed = _stable_seed(
                        model_manifest_sha256,
                        block.task_id,
                        block.replicate,
                        q3.REPAIR_ARM,
                        repair_number,
                    )
                    attempt_dir = repair_dir / "attempts" / f"a{repair_number:02d}"
                    attempt = run_generation_attempt(
                        attempt_dir=attempt_dir,
                        prompt=prompt,
                        seed=seed,
                        generator=generator,
                        model_id=model_id,
                        model_manifest_sha256=model_manifest_sha256,
                        evaluator=evaluator,
                    )
                    chain.append(
                        {
                            "repair_number": repair_number,
                            "attempt_sha256": q3._sha256_file(attempt_dir / "attempt.json"),
                            "usable_response": bool(attempt["usable_response"]),
                            "diagnostic_passed": bool(attempt["diagnostic_report"].get("passed")),
                        }
                    )
                    if attempt["usable_response"]:
                        source = str(attempt["response"]["code"])
                        report = attempt["diagnostic_report"]
                    if bool(report.get("passed")):
                        break
            terminal = {
                "artifact_type": "q3_local_model_repair_cell",
                "schema_version": 1,
                "initial_source_sha256": str(initial.get("source_sha256") or ""),
                "repairs_used": len(chain),
                "repair_chain": chain,
                "final_source_sha256": _sha256_bytes(source.encode("utf-8")),
                "final_source": source,
                "diagnostic_report": report,
                "diagnostic_passed": bool(report.get("passed")),
            }
            _write_json(terminal_path, terminal)
        row = {
            "block_id": block.block_id,
            "task_id": block.task_id,
            "replicate": block.replicate,
            "repairs_used": int(terminal["repairs_used"]),
            "diagnostic_passed": bool(terminal["diagnostic_passed"]),
        }
        rows.append(row)
        print(json.dumps(row, ensure_ascii=True, sort_keys=True), flush=True)
    return rows


def _terminal_candidate(
    *,
    block: q3.Block,
    arm: str,
    output_root: Path,
    model_id: str,
) -> dict[str, Any]:
    cell_dir = q3._cell_dir(
        output_root,
        model_id=model_id,
        arm=arm,
        task_id=block.task_id,
        replicate=block.replicate,
    )
    terminal_path = cell_dir / "cell.json"
    if not terminal_path.is_file():
        raise q3.ExperimentContractError(
            f"all terminal candidates must exist before confirmation: {terminal_path}"
        )
    terminal = _load_json(terminal_path)
    if arm == q3.REPAIR_ARM:
        source = str(terminal.get("final_source") or "")
        claimed_source_hash = str(terminal.get("final_source_sha256") or "")
    else:
        response = terminal.get("response")
        source = str(response.get("code") or "") if isinstance(response, Mapping) else ""
        claimed_source_hash = str(terminal.get("source_sha256") or "")
    source_hash = _sha256_bytes(source.encode("utf-8"))
    if claimed_source_hash != source_hash:
        raise q3.ExperimentContractError(
            f"terminal source hash mismatch before confirmation: {terminal_path}"
        )
    diagnostic_report = terminal.get("diagnostic_report")
    if not isinstance(diagnostic_report, Mapping):
        raise q3.ExperimentContractError(
            f"terminal diagnostic report is missing before confirmation: {terminal_path}"
        )
    if diagnostic_report.get("endpoint") != "diagnostic":
        raise q3.ExperimentContractError(
            f"terminal report is not diagnostic before confirmation: {terminal_path}"
        )
    if str(diagnostic_report.get("source_sha256") or "") != source_hash:
        raise q3.ExperimentContractError(
            f"terminal diagnostic report source hash mismatch: {terminal_path}"
        )
    return {
        "arm": arm,
        "block_id": block.block_id,
        "cell_dir": cell_dir,
        "diagnostic_passed": bool(diagnostic_report.get("passed")),
        "replicate": block.replicate,
        "source": source,
        "source_sha256": source_hash,
        "task_id": block.task_id,
        "terminal_sha256": q3._sha256_file(terminal_path),
    }


def _failed_confirmation_report(source: str, message: str) -> dict[str, Any]:
    return {
        "artifact_type": "paper_strategy_runtime_conformance",
        "schema_version": runtime_conformance.SCHEMA_VERSION,
        "source_id": "<confirmation_claim>",
        "source_sha256": _sha256_bytes(source.encode("utf-8")),
        "endpoint": "confirmation",
        "input_error": {"type": "ConfirmationEvaluationError", "message": message},
        "static": {"accepted": False},
        "runtime": {
            "attempted": False,
            "endpoint": "confirmation",
            "endpoint_passed": False,
            "passed": False,
            "checks": {},
            "endpoints": {},
        },
        "endpoint_passed": False,
        "passed": False,
    }


def _validate_confirmation_claim(
    claim: Mapping[str, Any],
    *,
    claim_dir: Path,
    source_sha256: str,
    model_id: str,
    model_manifest_sha256: str,
    candidate_bindings: list[dict[str, Any]],
    experiment_bindings: Mapping[str, str],
) -> None:
    if claim.get("artifact_type") != "q3_local_model_confirmation_claim":
        raise q3.ExperimentContractError("unexpected confirmation claim artifact_type")
    claimed_self_hash = str(claim.get("claim_sha256") or "")
    projection = {key: value for key, value in claim.items() if key != "claim_sha256"}
    if claimed_self_hash != q3._stable_hash(projection):
        raise q3.ExperimentContractError("confirmation claim self-hash is invalid")
    expected = {
        "source_sha256": source_sha256,
        "model_id": model_id,
        "model_manifest_sha256": model_manifest_sha256,
        "candidate_bindings": candidate_bindings,
        "experiment_bindings": dict(experiment_bindings),
    }
    for key, value in expected.items():
        if claim.get(key) != value:
            raise q3.ExperimentContractError(f"confirmation claim binding differs: {key}")
    request_path = Path(claim_dir) / "request.json"
    report_path = Path(claim_dir) / "report.json"
    if not request_path.is_file() or not report_path.is_file():
        raise q3.ExperimentContractError("confirmation claim evidence files are missing")
    if str(claim.get("request_file_sha256") or "") != q3._sha256_file(request_path):
        raise q3.ExperimentContractError("confirmation request file hash is invalid")
    if str(claim.get("report_file_sha256") or "") != q3._sha256_file(report_path):
        raise q3.ExperimentContractError("confirmation report file hash is invalid")
    request = _load_json(request_path)
    if (
        request.get("endpoint") != "confirmation"
        or request.get("source_sha256") != source_sha256
        or _sha256_bytes(str(request.get("source") or "").encode("utf-8")) != source_sha256
        or request.get("model_id") != model_id
        or request.get("model_manifest_sha256") != model_manifest_sha256
        or request.get("candidate_bindings") != candidate_bindings
        or request.get("experiment_bindings") != dict(experiment_bindings)
    ):
        raise q3.ExperimentContractError("confirmation request bindings are invalid")
    report = _load_json(report_path)
    observed_errors: list[str] = []
    if report.get("endpoint") != "confirmation":
        observed_errors.append("report endpoint is not confirmation")
    if str(report.get("source_sha256") or "") != source_sha256:
        observed_errors.append("report source hash differs from request")
    if claim.get("report_binding_errors") != observed_errors:
        raise q3.ExperimentContractError("confirmation report binding errors are inconsistent")
    expected_passed = bool(not observed_errors and report.get("passed"))
    if claim.get("confirmation_passed") is not expected_passed:
        raise q3.ExperimentContractError("confirmation pass outcome is inconsistent")


def run_confirmation_claim(
    *,
    claim_dir: Path,
    source: str,
    candidate_bindings: list[dict[str, Any]],
    model_id: str,
    model_manifest_sha256: str,
    experiment_bindings: Mapping[str, str],
    evaluator: Callable[[str], dict[str, Any]] = _evaluate_confirmation_source,
) -> dict[str, Any]:
    source_hash = _sha256_bytes(source.encode("utf-8"))
    claim_path = claim_dir / "claim.json"
    if claim_path.is_file():
        existing = _load_json(claim_path)
        _validate_confirmation_claim(
            existing,
            claim_dir=claim_dir,
            source_sha256=source_hash,
            model_id=model_id,
            model_manifest_sha256=model_manifest_sha256,
            candidate_bindings=candidate_bindings,
            experiment_bindings=experiment_bindings,
        )
        return existing
    if claim_dir.exists() and any(claim_dir.iterdir()):
        raise q3.ExperimentContractError(
            f"incomplete confirmation claim requires manual audit: {claim_dir}"
        )
    claim_dir.mkdir(parents=True)
    request = {
        "artifact_type": "q3_local_model_confirmation_request",
        "schema_version": 1,
        "started_at_utc": _utc_now(),
        "endpoint": "confirmation",
        "source": source,
        "source_sha256": source_hash,
        "model_id": model_id,
        "model_manifest_sha256": model_manifest_sha256,
        "candidate_bindings": candidate_bindings,
        "experiment_bindings": dict(experiment_bindings),
    }
    request_path = claim_dir / "request.json"
    _write_json(request_path, request)
    try:
        raw_report: Any = evaluator(source)
    except BaseException as exc:
        raw_report = _failed_confirmation_report(source, f"{type(exc).__name__}: {exc}")
    if not isinstance(raw_report, Mapping):
        report = _failed_confirmation_report(
            source,
            f"confirmation evaluator returned {type(raw_report).__name__}, expected object",
        )
    else:
        report = dict(raw_report)
    raw_report_path = claim_dir / "report.json"
    _write_json(raw_report_path, report)
    binding_errors: list[str] = []
    if report.get("endpoint") != "confirmation":
        binding_errors.append("report endpoint is not confirmation")
    if str(report.get("source_sha256") or "") != source_hash:
        binding_errors.append("report source hash differs from request")
    confirmation_passed = bool(not binding_errors and report.get("passed"))
    claim = {
        "artifact_type": "q3_local_model_confirmation_claim",
        "schema_version": 1,
        "started_at_utc": request["started_at_utc"],
        "finished_at_utc": _utc_now(),
        "endpoint": "confirmation",
        "source_sha256": source_hash,
        "model_id": model_id,
        "model_manifest_sha256": model_manifest_sha256,
        "candidate_bindings": candidate_bindings,
        "experiment_bindings": dict(experiment_bindings),
        "request_file_sha256": q3._sha256_file(request_path),
        "report_file_sha256": q3._sha256_file(raw_report_path),
        "report_binding_errors": binding_errors,
        "confirmation_passed": confirmation_passed,
    }
    claim["claim_sha256"] = q3._stable_hash(claim)
    _write_json(claim_path, claim)
    _validate_confirmation_claim(
        claim,
        claim_dir=claim_dir,
        source_sha256=source_hash,
        model_id=model_id,
        model_manifest_sha256=model_manifest_sha256,
        candidate_bindings=candidate_bindings,
        experiment_bindings=experiment_bindings,
    )
    return claim


def run_confirmation_schedule(
    *,
    blocks: list[q3.Block],
    output_root: Path,
    model_id: str,
    model_manifest_sha256: str,
    experiment_bindings: Mapping[str, str] | None = None,
    evaluator: Callable[[str], dict[str, Any]] = _evaluate_confirmation_source,
) -> list[dict[str, Any]]:
    candidates = [
        _terminal_candidate(
            block=block,
            arm=arm,
            output_root=output_root,
            model_id=model_id,
        )
        for block in sorted(blocks, key=lambda item: item.sequence)
        for arm in CONFIRMATION_ARMS
    ]
    by_source: dict[str, list[dict[str, Any]]] = {}
    source_text: dict[str, str] = {}
    for candidate in candidates:
        source_hash = str(candidate["source_sha256"])
        source_text[source_hash] = str(candidate["source"])
        by_source.setdefault(source_hash, []).append(
            {
                "arm": str(candidate["arm"]),
                "block_id": str(candidate["block_id"]),
                "task_id": str(candidate["task_id"]),
                "replicate": int(candidate["replicate"]),
                "terminal_sha256": str(candidate["terminal_sha256"]),
            }
        )
    claims: dict[str, dict[str, Any]] = {}
    claim_root = Path(output_root) / model_id / "confirmation_claims"
    bindings = dict(experiment_bindings or {})
    for source_hash in sorted(by_source, key=str.casefold):
        candidate_bindings = sorted(
            by_source[source_hash],
            key=lambda item: (
                str(item["task_id"]).casefold(),
                int(item["replicate"]),
                str(item["arm"]).casefold(),
            ),
        )
        claims[source_hash] = run_confirmation_claim(
            claim_dir=claim_root / source_hash,
            source=source_text[source_hash],
            candidate_bindings=candidate_bindings,
            model_id=model_id,
            model_manifest_sha256=model_manifest_sha256,
            experiment_bindings=bindings,
            evaluator=evaluator,
        )

    rows: list[dict[str, Any]] = []
    for candidate in candidates:
        source_hash = str(candidate["source_sha256"])
        claim = claims[source_hash]
        claim_path = claim_root / source_hash / "claim.json"
        record = {
            "artifact_type": "q3_local_model_candidate_confirmation",
            "schema_version": 1,
            "arm": str(candidate["arm"]),
            "block_id": str(candidate["block_id"]),
            "task_id": str(candidate["task_id"]),
            "replicate": int(candidate["replicate"]),
            "source_sha256": source_hash,
            "terminal_sha256": str(candidate["terminal_sha256"]),
            "diagnostic_passed": bool(candidate["diagnostic_passed"]),
            "confirmation_passed": bool(claim["confirmation_passed"]),
            "all_required_endpoints_passed": bool(
                candidate["diagnostic_passed"] and claim["confirmation_passed"]
            ),
            "confirmation_claim_path": claim_path.relative_to(output_root).as_posix(),
            "confirmation_claim_file_sha256": q3._sha256_file(claim_path),
            "confirmation_claim_sha256": str(claim["claim_sha256"]),
        }
        record_path = Path(candidate["cell_dir"]) / "confirmation.json"
        if record_path.is_file():
            if _load_json(record_path) != record:
                raise q3.ExperimentContractError(
                    f"candidate confirmation record differs from frozen claim: {record_path}"
                )
        else:
            _write_json(record_path, record)
        row = {
            "block_id": record["block_id"],
            "task_id": record["task_id"],
            "replicate": record["replicate"],
            "arm": record["arm"],
            "diagnostic_passed": record["diagnostic_passed"],
            "confirmation_passed": record["confirmation_passed"],
            "all_required_endpoints_passed": record["all_required_endpoints_passed"],
        }
        rows.append(row)
        print(json.dumps(row, ensure_ascii=True, sort_keys=True), flush=True)
    return rows


def _validate_manifest(
    path: Path,
    *,
    expected_model_id: str | None = None,
    expected_model_path: Path | None = None,
    expected_decoding_settings: Mapping[str, Any] | None = None,
    verify_checkpoint_files: bool = False,
) -> dict[str, Any]:
    try:
        return checkpoint_manifests.validate_manifest(
            path,
            expected_model_id=expected_model_id,
            expected_checkpoint_path=expected_model_path,
            expected_decoding_settings=expected_decoding_settings,
            verify_checkpoint_files=verify_checkpoint_files,
        )
    except checkpoint_manifests.CheckpointManifestError as exc:
        raise q3.ExperimentContractError(str(exc)) from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=q3.DEFAULT_PROTOCOL)
    parser.add_argument("--amendment", type=Path, default=q3.DEFAULT_AMENDMENT)
    parser.add_argument("--tasks", type=Path, default=q3.DEFAULT_TASKS)
    parser.add_argument("--schedule", type=Path, default=q3.DEFAULT_SCHEDULE)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--model-manifest", type=Path, required=True)
    parser.add_argument(
        "--phase",
        choices=("oneshot", "repair", "confirmation", "all"),
        default="all",
    )
    parser.add_argument("--max-new-tokens", type=int, default=1400)
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--top-p", type=float, default=0.95)
    args = parser.parse_args(argv)

    settings = GenerationSettings(
        max_new_tokens=int(args.max_new_tokens),
        temperature=float(args.temperature),
        top_p=float(args.top_p),
    )
    decoding_settings = settings.as_manifest_payload()
    amendment = q3.load_protocol_amendment(
        args.amendment,
        protocol_path=args.protocol,
        require_schedule_ready=True,
    )
    q3.assert_execution_authorized(amendment, execution_kind="local_open_weight")
    _protocol, tasks = q3.load_frozen_design(protocol_path=args.protocol, tasks_path=args.tasks)
    blocks = q3.load_schedule(
        args.schedule,
        protocol_path=args.protocol,
        amendment_path=args.amendment,
        tasks_path=args.tasks,
    )
    manifest = _validate_manifest(
        args.model_manifest,
        expected_model_id=args.model_id,
        expected_model_path=args.model_path,
        expected_decoding_settings=decoding_settings,
        verify_checkpoint_files=True,
    )
    manifest_hash = str(manifest["manifest_sha256"])
    q3.validate_model_campaign_binding(
        amendment,
        model_id=args.model_id,
        manifest_path=args.model_manifest,
        manifest_sha256=manifest_hash,
        manifest_file_sha256=q3._sha256_file(args.model_manifest),
        checkpoint_path=args.model_path,
        decoding_settings=decoding_settings,
    )
    output_root = args.output_root.resolve()
    if args.phase in {"oneshot", "repair", "all"}:
        generator = TransformersGenerator(args.model_path, settings=settings)
        if args.phase in {"oneshot", "all"}:
            run_one_shot_schedule(
                blocks=blocks,
                tasks=tasks,
                output_root=output_root,
                model_id=args.model_id,
                model_manifest_sha256=manifest_hash,
                generator=generator,
            )
        if args.phase in {"repair", "all"}:
            run_bounded_repairs(
                blocks=blocks,
                tasks=tasks,
                output_root=output_root,
                model_id=args.model_id,
                model_manifest_sha256=manifest_hash,
                generator=generator,
            )
    if args.phase in {"confirmation", "all"}:
        run_confirmation_schedule(
            blocks=blocks,
            output_root=output_root,
            model_id=args.model_id,
            model_manifest_sha256=manifest_hash,
            experiment_bindings={
                "protocol_file_sha256": q3._sha256_file(args.protocol),
                "amendment_file_sha256": q3._sha256_file(args.amendment),
                "tasks_file_sha256": q3._sha256_file(args.tasks),
                "schedule_file_sha256": q3._sha256_file(args.schedule),
                "model_manifest_file_sha256": q3._sha256_file(args.model_manifest),
            },
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
