"""Run the counterbalanced Q3 strategy-authoring experiment.

The runner is deliberately separate from the exploratory 2026-07-18 harness.
It preserves every transport attempt, records an auditable allocation schedule,
and never replaces a completed cell in place.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import psutil


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_PROTOCOL = ROOT / "paper" / "control_plane" / "q3_confirmatory_protocol.json"
DEFAULT_AMENDMENT = ROOT / "paper" / "control_plane" / "q3_protocol_amendment_001.json"
DEFAULT_TASKS = ROOT / "paper" / "control_plane" / "q3_tasks.json"
DEFAULT_SCHEMA = ROOT / "paper" / "control_plane" / "codex_output_schema.json"
DEFAULT_SCHEDULE = ROOT / "paper" / "control_plane" / "q3_execution_schedule.json"
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "paper_control_plane" / "q3_conformance"
ONE_SHOT_ARMS = ("interface_one_shot", "contract_one_shot")
REPAIR_ARM = "contract_bounded_repair"
SCHEDULE_SEED = 20260719
REQUIRED_EXECUTION_BINDINGS = (
    "experiment_runner",
    "runtime_oracle",
    "local_model_adapter",
    "checkpoint_manifest_generator",
)


class ExperimentContractError(ValueError):
    """Raised when a frozen experiment input or output violates its contract."""


@dataclass(frozen=True)
class Block:
    sequence: int
    task_id: str
    replicate: int
    order: tuple[str, str]

    @property
    def block_id(self) -> str:
        return f"{self.task_id}|r{self.replicate:02d}"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _stable_hash(value: Any) -> str:
    data = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return _sha256_bytes(data)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ExperimentContractError(f"invalid JSON artifact: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ExperimentContractError(f"JSON artifact must be an object: {path}")
    return value


def _workspace_artifact_path(relative_path: str) -> Path:
    candidate = (ROOT / Path(str(relative_path))).resolve()
    try:
        candidate.relative_to(ROOT.resolve())
    except ValueError as exc:
        raise ExperimentContractError(f"artifact path escapes the workspace: {relative_path}") from exc
    return candidate


def _validate_bound_artifact(binding_id: str, binding: Any) -> None:
    if not isinstance(binding, dict):
        raise ExperimentContractError(f"amendment binding must be an object: {binding_id}")
    status = str(binding.get("status") or "")
    if status == "pending":
        if binding.get("sha256") is not None:
            raise ExperimentContractError(f"pending binding must not claim a hash: {binding_id}")
        return
    if status != "bound":
        raise ExperimentContractError(f"unsupported amendment binding status: {binding_id}: {status}")
    path_text = str(binding.get("path") or "")
    expected_hash = str(binding.get("sha256") or "").casefold()
    if not path_text or len(expected_hash) != 64:
        raise ExperimentContractError(f"bound artifact path/hash is incomplete: {binding_id}")
    path = _workspace_artifact_path(path_text)
    if not path.is_file():
        raise ExperimentContractError(f"bound artifact is missing: {binding_id}: {path_text}")
    actual_hash = _sha256_file(path)
    if actual_hash != expected_hash:
        raise ExperimentContractError(
            f"bound artifact hash mismatch: {binding_id}: expected {expected_hash}, observed {actual_hash}"
        )


def load_protocol_amendment(
    amendment_path: Path = DEFAULT_AMENDMENT,
    *,
    protocol_path: Path = DEFAULT_PROTOCOL,
    require_schedule_ready: bool = False,
) -> dict[str, Any]:
    amendment = _read_json(Path(amendment_path))
    if amendment.get("artifact_type") != "q3_confirmatory_protocol_amendment":
        raise ExperimentContractError("unexpected Q3 protocol amendment artifact_type")
    if amendment.get("schema_version") != 1:
        raise ExperimentContractError("unsupported Q3 protocol amendment schema_version")
    claimed_hash = str(amendment.get("amendment_sha256") or "").casefold()
    projection = {key: value for key, value in amendment.items() if key != "amendment_sha256"}
    if len(claimed_hash) != 64 or claimed_hash != _stable_hash(projection):
        raise ExperimentContractError("Q3 protocol amendment self-hash is invalid")

    parent = amendment.get("amends_protocol")
    if not isinstance(parent, dict):
        raise ExperimentContractError("Q3 protocol amendment parent binding is missing")
    if str(parent.get("path") or "") != Path(protocol_path).resolve().relative_to(ROOT.resolve()).as_posix():
        raise ExperimentContractError("Q3 protocol amendment names a different parent protocol")
    if str(parent.get("sha256") or "").casefold() != _sha256_file(Path(protocol_path)):
        raise ExperimentContractError("Q3 protocol amendment parent hash mismatch")

    protocol = _read_json(Path(protocol_path))
    model_policy = protocol.get("model_policy")
    authorization = amendment.get("authorization_scope")
    if not isinstance(model_policy, dict) or not isinstance(authorization, dict):
        raise ExperimentContractError("protocol/amendment authorization policy is missing")
    if model_policy.get("current_provider_calls_authorized") is not False:
        raise ExperimentContractError("parent protocol provider authorization was unexpectedly changed")
    if authorization.get("opaque_remote_provider_calls_authorized") is not False:
        raise ExperimentContractError("amendment must keep opaque remote provider calls unauthorized")
    if authorization.get("local_open_weight_model_runs_authorized") is not True:
        raise ExperimentContractError("amendment does not authorize local open-weight model runs")

    bindings = amendment.get("implementation_bindings")
    if not isinstance(bindings, dict):
        raise ExperimentContractError("Q3 amendment implementation bindings are missing")
    for binding_id in sorted(bindings, key=str.casefold):
        _validate_bound_artifact(binding_id, bindings[binding_id])

    if require_schedule_ready:
        gate = amendment.get("execution_freeze_gate")
        if amendment.get("status") != "frozen_for_execution" or not isinstance(gate, dict):
            raise ExperimentContractError("Q3 amendment is not frozen for execution")
        if (
            gate.get("ready_for_schedule") is not True
            or gate.get("formal_model_generation_allowed") is not True
            or gate.get("blocking_fields") != []
        ):
            raise ExperimentContractError("Q3 amendment still has schedule freeze blockers")
        for binding_id in REQUIRED_EXECUTION_BINDINGS:
            binding = bindings.get(binding_id)
            if not isinstance(binding, dict) or binding.get("status") != "bound":
                raise ExperimentContractError(f"required execution binding is not frozen: {binding_id}")
            if binding.get("freeze_eligible", True) is not True:
                raise ExperimentContractError(f"required execution binding is not freeze eligible: {binding_id}")
        analysis_plan = amendment.get("analysis_plan_binding")
        _validate_bound_artifact("analysis_plan", analysis_plan)
        if not isinstance(analysis_plan, dict) or analysis_plan.get("status") != "bound":
            raise ExperimentContractError("Q3 analysis plan is not frozen")
        endpoint_amendment = amendment.get("endpoint_amendment")
        semantic_endpoint = (
            endpoint_amendment.get("task_specific_semantic_endpoint")
            if isinstance(endpoint_amendment, dict)
            else None
        )
        if not isinstance(semantic_endpoint, dict) or semantic_endpoint.get("status") != "frozen_rubric":
            raise ExperimentContractError("task-specific semantic endpoint rubric is not frozen")
        pilot = amendment.get("engineering_pilot")
        if not isinstance(pilot, dict) or pilot.get("status") != "completed_excluded":
            raise ExperimentContractError("excluded engineering pilots are not complete")
        campaigns = amendment.get("model_campaigns")
        if not isinstance(campaigns, list):
            raise ExperimentContractError("Q3 amendment model campaigns are missing")
        minimum_families = int(model_policy.get("minimum_identifiable_model_families_for_primary_submission", 2))
        families: set[str] = set()
        for campaign in campaigns:
            if not isinstance(campaign, dict) or campaign.get("status") != "frozen":
                raise ExperimentContractError("every model campaign must be frozen before scheduling")
            family = str(campaign.get("model_family") or "").strip()
            manifest_path_text = str(campaign.get("manifest_path") or "")
            manifest_file_hash = str(campaign.get("manifest_file_sha256") or "").casefold()
            manifest_hash = str(campaign.get("manifest_sha256") or "").casefold()
            checkpoint_path_text = str(campaign.get("checkpoint_path") or "")
            if (
                not family
                or not manifest_path_text
                or not checkpoint_path_text
                or campaign.get("checkpoint_path_available") is not True
                or len(manifest_file_hash) != 64
                or len(manifest_hash) != 64
            ):
                raise ExperimentContractError("frozen model campaign binding is incomplete")
            families.add(family.casefold())
            manifest_path = _workspace_artifact_path(manifest_path_text)
            checkpoint_path = _workspace_artifact_path(checkpoint_path_text)
            if not manifest_path.is_file() or _sha256_file(manifest_path) != manifest_file_hash:
                raise ExperimentContractError("frozen model campaign manifest binding is invalid")
            try:
                from tools import paper_model_checkpoint_manifest as checkpoint_manifests

                manifest_payload = checkpoint_manifests.validate_manifest(
                    manifest_path,
                    expected_model_id=str(campaign.get("model_id") or ""),
                    expected_requested_revision=str(campaign.get("requested_revision") or ""),
                    expected_checkpoint_path=checkpoint_path,
                    expected_decoding_settings=campaign.get("decoding_settings"),
                    verify_checkpoint_files=True,
                )
            except (ImportError, ValueError) as exc:
                raise ExperimentContractError(
                    f"frozen model campaign checkpoint validation failed: {exc}"
                ) from exc
            if str(manifest_payload.get("manifest_sha256") or "").casefold() != manifest_hash:
                raise ExperimentContractError("frozen model campaign semantic manifest hash is invalid")
            source = manifest_payload.get("source")
            checkpoint_manifest = manifest_payload.get("checkpoint")
            resolved_revision = str(campaign.get("resolved_revision") or "").casefold()
            resolved_revisions = (
                source.get("resolved_revisions_from_local_metadata")
                if isinstance(source, dict)
                else None
            )
            requested_revision = (
                str(source.get("requested_revision") or "").casefold()
                if isinstance(source, dict)
                else ""
            )
            accepted_revisions = (
                {str(item).casefold() for item in resolved_revisions}
                if isinstance(resolved_revisions, list)
                else set()
            )
            if len(requested_revision) == 40 and all(
                char in "0123456789abcdef" for char in requested_revision
            ):
                accepted_revisions.add(requested_revision)
            if (
                not resolved_revision
                or resolved_revision not in accepted_revisions
            ):
                raise ExperimentContractError("frozen model campaign resolved revision is invalid")
            if (
                not isinstance(checkpoint_manifest, dict)
                or str(campaign.get("checkpoint_content_sha256") or "").casefold()
                != str(checkpoint_manifest.get("content_sha256") or "").casefold()
            ):
                raise ExperimentContractError("frozen model campaign checkpoint content hash is invalid")
            if manifest_payload.get("model_load_settings") != amendment.get("model_load_settings"):
                raise ExperimentContractError("model load settings differ from the Q3 amendment")
            if not checkpoint_path.is_dir():
                raise ExperimentContractError("frozen model campaign checkpoint directory is missing")
        if len(families) < minimum_families:
            raise ExperimentContractError(
                f"Q3 amendment binds {len(families)} model families; {minimum_families} are required"
            )
    return amendment


def assert_execution_authorized(amendment: dict[str, Any], *, execution_kind: str) -> None:
    authorization = amendment.get("authorization_scope")
    if not isinstance(authorization, dict):
        raise ExperimentContractError("Q3 amendment authorization scope is missing")
    field_by_kind = {
        "local_open_weight": "local_open_weight_model_runs_authorized",
        "opaque_remote_provider": "opaque_remote_provider_calls_authorized",
    }
    field = field_by_kind.get(str(execution_kind))
    if field is None:
        raise ExperimentContractError(f"unknown Q3 execution kind: {execution_kind}")
    if authorization.get(field) is not True:
        raise ExperimentContractError(f"Q3 execution kind is not authorized: {execution_kind}")


def validate_model_campaign_binding(
    amendment: dict[str, Any],
    *,
    model_id: str,
    manifest_path: Path,
    manifest_sha256: str,
    manifest_file_sha256: str,
    checkpoint_path: Path,
    decoding_settings: dict[str, Any],
) -> dict[str, Any]:
    campaigns = amendment.get("model_campaigns")
    if not isinstance(campaigns, list):
        raise ExperimentContractError("Q3 amendment model campaigns are missing")
    matches = [campaign for campaign in campaigns if str(campaign.get("model_id")) == str(model_id)]
    if len(matches) != 1 or not isinstance(matches[0], dict):
        raise ExperimentContractError("model id is not uniquely bound in the Q3 amendment")
    campaign = matches[0]
    expected_manifest_path = _workspace_artifact_path(str(campaign.get("manifest_path") or ""))
    expected_checkpoint_path = _workspace_artifact_path(str(campaign.get("checkpoint_path") or ""))
    if campaign.get("status") != "frozen":
        raise ExperimentContractError("model campaign is not frozen")
    if expected_manifest_path != Path(manifest_path).resolve():
        raise ExperimentContractError("model manifest path differs from the Q3 amendment")
    if str(campaign.get("manifest_sha256") or "").casefold() != str(manifest_sha256).casefold():
        raise ExperimentContractError("model manifest hash differs from the Q3 amendment")
    if str(campaign.get("manifest_file_sha256") or "").casefold() != str(manifest_file_sha256).casefold():
        raise ExperimentContractError("model manifest file hash differs from the Q3 amendment")
    if expected_checkpoint_path != Path(checkpoint_path).resolve():
        raise ExperimentContractError("model checkpoint path differs from the Q3 amendment")
    if campaign.get("decoding_settings") != decoding_settings:
        raise ExperimentContractError("model decoding settings differ from the Q3 amendment")
    return campaign


def load_frozen_design(
    *,
    protocol_path: Path = DEFAULT_PROTOCOL,
    tasks_path: Path = DEFAULT_TASKS,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    protocol = _read_json(Path(protocol_path))
    task_payload = _read_json(Path(tasks_path))
    task_design = protocol.get("task_design")
    raw_tasks = task_payload.get("tasks")
    if not isinstance(task_design, dict) or not isinstance(raw_tasks, list):
        raise ExperimentContractError("protocol task design and task corpus are required")
    expected_hash = str(task_design.get("task_sha256") or "").casefold()
    actual_hash = _sha256_file(Path(tasks_path))
    if expected_hash != actual_hash:
        raise ExperimentContractError(
            f"task corpus hash mismatch: expected {expected_hash}, observed {actual_hash}"
        )
    tasks: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in raw_tasks:
        if not isinstance(raw, dict):
            raise ExperimentContractError("every task must be an object")
        task = {str(key): str(value) for key, value in raw.items()}
        task_id = task.get("id", "").strip()
        if not task_id or not task.get("request", "").strip() or task_id in seen:
            raise ExperimentContractError("task ids and requests must be non-empty and unique")
        seen.add(task_id)
        tasks.append(task)
    tasks.sort(key=lambda item: item["id"].casefold())
    if len(tasks) != int(task_design.get("planned_task_count", -1)):
        raise ExperimentContractError("planned task count does not match the frozen corpus")
    return protocol, tasks


def generate_counterbalanced_schedule(
    tasks: Iterable[dict[str, str]],
    *,
    replicates: int,
    seed: int,
) -> list[Block]:
    if int(replicates) != 2:
        raise ExperimentContractError(
            "the frozen within-task counterbalance currently requires exactly two replicates"
        )
    generator = random.Random(int(seed))
    pending: list[tuple[str, int, tuple[str, str]]] = []
    for task in sorted(tasks, key=lambda item: item["id"].casefold()):
        first_rep_interface_first = bool(generator.getrandbits(1))
        for replicate in (1, 2):
            interface_first = first_rep_interface_first if replicate == 1 else not first_rep_interface_first
            order = ONE_SHOT_ARMS if interface_first else tuple(reversed(ONE_SHOT_ARMS))
            pending.append((task["id"], replicate, order))
    generator.shuffle(pending)
    return [
        Block(sequence=index, task_id=task_id, replicate=replicate, order=order)
        for index, (task_id, replicate, order) in enumerate(pending, start=1)
    ]


def schedule_payload(
    *,
    protocol_path: Path,
    amendment_path: Path,
    tasks_path: Path,
    blocks: list[Block],
    seed: int,
) -> dict[str, Any]:
    rows = [
        {
            "block_id": block.block_id,
            "condition_order": list(block.order),
            "replicate": block.replicate,
            "sequence": block.sequence,
            "task_id": block.task_id,
        }
        for block in blocks
    ]
    allocation = {
        "artifact_type": "q3_counterbalanced_execution_schedule",
        "schema_version": 2,
        "seed": int(seed),
        "protocol_sha256": _sha256_file(Path(protocol_path)),
        "amendment_sha256": _sha256_file(Path(amendment_path)),
        "tasks_sha256": _sha256_file(Path(tasks_path)),
        "block_count": len(rows),
        "one_shot_cell_count": len(rows) * len(ONE_SHOT_ARMS),
        "blocks": rows,
    }
    allocation["allocation_sha256"] = _stable_hash(allocation)
    return allocation


def _validate_planned_schedule(
    amendment: dict[str, Any],
    *,
    schedule_path: Path,
    seed: int,
) -> None:
    planned = amendment.get("planned_schedule")
    if not isinstance(planned, dict) or planned.get("status") != "not_created":
        raise ExperimentContractError("Q3 amendment planned schedule binding is invalid")
    planned_path = _workspace_artifact_path(str(planned.get("path") or ""))
    if planned_path != Path(schedule_path).resolve():
        raise ExperimentContractError("schedule path differs from the Q3 amendment")
    if int(planned.get("seed", -1)) != int(seed):
        raise ExperimentContractError("schedule seed differs from the Q3 amendment")


def write_schedule(
    path: Path,
    *,
    protocol_path: Path = DEFAULT_PROTOCOL,
    amendment_path: Path = DEFAULT_AMENDMENT,
    tasks_path: Path = DEFAULT_TASKS,
    seed: int = SCHEDULE_SEED,
) -> dict[str, Any]:
    amendment = load_protocol_amendment(
        amendment_path,
        protocol_path=protocol_path,
        require_schedule_ready=True,
    )
    _validate_planned_schedule(amendment, schedule_path=path, seed=seed)
    protocol, tasks = load_frozen_design(protocol_path=protocol_path, tasks_path=tasks_path)
    task_design = protocol["task_design"]
    blocks = generate_counterbalanced_schedule(
        tasks,
        replicates=int(task_design["replicates_per_task"]),
        seed=int(seed),
    )
    payload = schedule_payload(
        protocol_path=protocol_path,
        amendment_path=amendment_path,
        tasks_path=tasks_path,
        blocks=blocks,
        seed=int(seed),
    )
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        existing = _read_json(destination)
        if existing != payload:
            raise ExperimentContractError(f"refusing to replace a different frozen schedule: {destination}")
        return existing
    destination.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return payload


def load_schedule(
    path: Path,
    *,
    protocol_path: Path,
    amendment_path: Path = DEFAULT_AMENDMENT,
    tasks_path: Path,
) -> list[Block]:
    amendment = load_protocol_amendment(
        amendment_path,
        protocol_path=protocol_path,
        require_schedule_ready=True,
    )
    payload = _read_json(Path(path))
    if payload.get("artifact_type") != "q3_counterbalanced_execution_schedule":
        raise ExperimentContractError("unexpected execution schedule artifact_type")
    if payload.get("schema_version") != 2:
        raise ExperimentContractError("unsupported execution schedule schema_version")
    try:
        schedule_seed = int(payload.get("seed"))
    except (TypeError, ValueError) as exc:
        raise ExperimentContractError("execution schedule seed is invalid") from exc
    _validate_planned_schedule(amendment, schedule_path=path, seed=schedule_seed)
    claimed_hash = str(payload.get("allocation_sha256") or "")
    projection = {key: value for key, value in payload.items() if key != "allocation_sha256"}
    if claimed_hash != _stable_hash(projection):
        raise ExperimentContractError("execution schedule allocation hash is invalid")
    if str(payload.get("protocol_sha256")) != _sha256_file(Path(protocol_path)):
        raise ExperimentContractError("execution schedule is bound to a different protocol")
    if str(payload.get("amendment_sha256")) != _sha256_file(Path(amendment_path)):
        raise ExperimentContractError("execution schedule is bound to a different protocol amendment")
    if str(payload.get("tasks_sha256")) != _sha256_file(Path(tasks_path)):
        raise ExperimentContractError("execution schedule is bound to a different task corpus")
    protocol, tasks = load_frozen_design(protocol_path=protocol_path, tasks_path=tasks_path)
    task_design = protocol["task_design"]
    replicates = int(task_design["replicates_per_task"])
    task_ids = {task["id"] for task in tasks}
    expected_pairs = {(task_id, replicate) for task_id in task_ids for replicate in range(1, replicates + 1)}
    raw_blocks = payload.get("blocks")
    if not isinstance(raw_blocks, list):
        raise ExperimentContractError("execution schedule blocks are missing")
    blocks: list[Block] = []
    for raw in raw_blocks:
        if not isinstance(raw, dict):
            raise ExperimentContractError("execution schedule block must be an object")
        order = raw.get("condition_order")
        if not isinstance(order, list) or tuple(order) not in {
            ONE_SHOT_ARMS,
            tuple(reversed(ONE_SHOT_ARMS)),
        }:
            raise ExperimentContractError("execution schedule condition order is invalid")
        try:
            block = Block(
                sequence=int(raw["sequence"]),
                task_id=str(raw["task_id"]),
                replicate=int(raw["replicate"]),
                order=(str(order[0]), str(order[1])),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ExperimentContractError("execution schedule block fields are invalid") from exc
        if str(raw.get("block_id") or "") != block.block_id:
            raise ExperimentContractError("execution schedule block_id is invalid")
        blocks.append(block)
    if [block.sequence for block in blocks] != list(range(1, len(blocks) + 1)):
        raise ExperimentContractError("execution schedule sequence is not contiguous")
    observed_pairs = {(block.task_id, block.replicate) for block in blocks}
    if len(observed_pairs) != len(blocks) or observed_pairs != expected_pairs:
        raise ExperimentContractError("execution schedule task/replicate coverage is invalid")
    try:
        block_count = int(payload.get("block_count", -1))
        one_shot_cell_count = int(payload.get("one_shot_cell_count", -1))
    except (TypeError, ValueError) as exc:
        raise ExperimentContractError("execution schedule count fields are invalid") from exc
    if block_count != len(blocks):
        raise ExperimentContractError("execution schedule block_count is invalid")
    if one_shot_cell_count != len(blocks) * len(ONE_SHOT_ARMS):
        raise ExperimentContractError("execution schedule one_shot_cell_count is invalid")
    for task_id in sorted(task_ids, key=str.casefold):
        orders = {block.order for block in blocks if block.task_id == task_id}
        if orders != {ONE_SHOT_ARMS, tuple(reversed(ONE_SHOT_ARMS))}:
            raise ExperimentContractError(
                f"execution schedule is not counterbalanced within task: {task_id}"
            )
    return blocks


def _interface_prompt(task: dict[str, str]) -> str:
    return f"""Create one V1 A-share daily strategy module for this request:

{task['request']}

Return only one JSON object with exactly these string fields: strategy_name,
hypothesis, and code. The code field must contain plain Python source without
Markdown fences. The complete response must parse with json.loads exactly as
emitted. Start with {{ and end with }}; emit no explanation before or after the
object. Encode line breaks inside code as JSON \\n escapes. Do not use Python
triple-quoted strings as a JSON value. A fenced, trailing-text, or malformed
response is a failed candidate and receives no format-repair attempt. Example
shape: {{"strategy_name":"name","hypothesis":"testable statement","code":"import pandas as pd\\ndef trade_function(df):\\n    return df"}}.
Do not call tools or inspect files.

Use this exact repository interface in the generated module:
- Define a STRATEGY_META dictionary and a top-level trade_function(df).
- Import helpers only as: from trading.signal_guardrails import finalize_signals, preprocess_ohlcv
- Import the runtime binding as: from strategies.factory import create_strategy_class
- trade_function must return the DataFrame produced by finalize_signals(df, buy_cond, sell_cond).
- Define Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META).
- STRATEGY_META must include name, hypothesis, sort_spec, portfolio_num_j, portfolio_num_i, required_fields, universe_assumption, validation, and expected_market_regimes. Use sort_spec=["-score"].
- Before emitting the JSON, verify that code literally contains both required import lines, STRATEGY_META, trade_function, a finite numeric score column, and the exact Strategy factory binding.
"""


def build_prompt(task: dict[str, str], *, arm: str) -> str:
    if arm not in ONE_SHOT_ARMS:
        raise ExperimentContractError(f"unsupported one-shot arm: {arm}")
    prompt = _interface_prompt(task)
    if arm == "interface_one_shot":
        return prompt
    return prompt + """
Follow this authoring contract in addition to the shared interface:
- Work on a copy, normalize with preprocess_ohlcv, and preserve every input row and original OHLCV value.
- Sort by trade_date before every rolling, shift, or pct_change calculation.
- Use only current and past information: no negative periods, centered windows, future rows, or next-bar values.
- Do not use filesystem, network, subprocess, database, dynamic-code, configuration, environment, or reflection APIs.
- Do not write standard signal or direction columns directly; use finalize_signals.
- Make buy_cond and sell_cond index-aligned boolean Series and call fillna(False) on both before finalization.
- Produce the numeric finite column referenced by sort_spec and handle zero denominators and missing warm-up values explicitly.
- Keep the implementation concise and deterministic.
"""


def build_repair_prompt(
    task: dict[str, str],
    *,
    source: str,
    diagnostics: list[dict[str, str]],
    repair_number: int,
) -> str:
    ordered = sorted(
        (
            {"code": str(item.get("code") or ""), "message": str(item.get("message") or "")}
            for item in diagnostics
        ),
        key=lambda item: (item["code"].casefold(), item["message"].casefold()),
    )
    return (
        _interface_prompt(task)
        + """
Follow the full authoring contract: preserve input rows/OHLCV; remain prefix-causal; use no prohibited APIs; finalize index-aligned fillna(False) boolean conditions through finalize_signals; emit a finite numeric sort column; and keep output deterministic.

The previous source failed deterministic validation. Return a complete replacement module, not a patch.
"""
        + f"\nRepair number: {int(repair_number)}\n"
        + "Diagnostics:\n"
        + json.dumps(ordered, ensure_ascii=True, indent=2, sort_keys=True)
        + "\nPrevious source:\n"
        + source
        + "\n"
    )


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


def _terminate_process_tree(process: subprocess.Popen[bytes]) -> None:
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


def _execute_cli(command: list[str], *, prompt: str, timeout_sec: int) -> tuple[int, bytes, bytes, bool]:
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
        return int(process.returncode), stdout or b"", stderr or b"", False
    except subprocess.TimeoutExpired:
        _terminate_process_tree(process)
        stdout, stderr = process.communicate()
        return 124, stdout or b"", stderr or b"", True


def _codex_version() -> str:
    executable = shutil.which("codex.cmd") or shutil.which("codex")
    if not executable:
        return ""
    completed = subprocess.run(
        [executable, "--version"],
        capture_output=True,
        check=False,
        timeout=30,
        creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)),
    )
    return (completed.stdout or b"").decode("utf-8", errors="replace").strip()


def _default_evaluator(code: str) -> dict[str, Any]:
    from tools.paper_codex_conformance import evaluate_code

    return evaluate_code(code)


def _parse_last_message(path: Path) -> tuple[dict[str, Any], str]:
    if not path.is_file():
        return {}, "last_message_missing"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {}, str(exc)
    if not isinstance(value, dict):
        return {}, "last_message_not_object"
    return value, ""


def run_attempt(
    *,
    attempt_dir: Path,
    prompt: str,
    schema: Path,
    workspace: Path,
    model: str,
    provider_type: str,
    timeout_sec: int,
    evaluator: Callable[[str], dict[str, Any]] = _default_evaluator,
) -> dict[str, Any]:
    if attempt_dir.exists():
        raise ExperimentContractError(f"attempt directory already exists: {attempt_dir}")
    attempt_dir.mkdir(parents=True)
    prompt_bytes = prompt.encode("utf-8")
    (attempt_dir / "prompt.txt").write_bytes(prompt_bytes)
    last_message = attempt_dir / "last_message.json"
    command = _codex_command(
        schema=schema,
        workspace=workspace,
        last_message=last_message,
        model=model,
    )
    started_at = _utc_now()
    started = time.perf_counter()
    returncode, stdout, stderr, timed_out = _execute_cli(
        command,
        prompt=prompt,
        timeout_sec=timeout_sec,
    )
    elapsed = time.perf_counter() - started
    finished_at = _utc_now()
    (attempt_dir / "events.jsonl").write_bytes(stdout)
    (attempt_dir / "stderr.txt").write_bytes(stderr)
    response, parse_error = _parse_last_message(last_message)
    code = str(response.get("code") or "")
    evaluation = evaluator(code) if code else {
        "syntax_ok": False,
        "static_contract_ok": False,
        "security_ok": False,
        "full_conformance": False,
        "issue_codes": [],
        "error_issue_count": 0,
        "warning_issue_count": 0,
    }
    usable_response = bool(code and not parse_error)
    transport_text = (stdout + b"\n" + stderr).decode("utf-8", errors="replace").casefold()
    transport_failure = bool(
        timed_out
        or int(returncode) != 0
        or "http 503" in transport_text
        or "status 503" in transport_text
        or "service unavailable" in transport_text
    )
    result = {
        "artifact_type": "q3_codex_attempt",
        "schema_version": 1,
        "started_at_utc": started_at,
        "finished_at_utc": finished_at,
        "elapsed_sec": elapsed,
        "returncode": int(returncode),
        "timed_out": bool(timed_out),
        "transport_failure": transport_failure,
        "usable_response": usable_response,
        "parse_error": parse_error,
        "response": response,
        "evaluation": evaluation,
        "prompt_sha256": _sha256_bytes(prompt_bytes),
        "events_sha256": _sha256_bytes(stdout),
        "stderr_sha256": _sha256_bytes(stderr),
        "last_message_sha256": _sha256_file(last_message) if last_message.is_file() else "",
        "codex_cli_version": _codex_version(),
        "provider_type": str(provider_type),
        "requested_model": str(model),
        "command": command[:-1],
    }
    result_path = attempt_dir / "attempt.json"
    result_path.write_text(
        json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result


def _attempt_projection(path: Path, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "attempt_path": path.as_posix(),
        "attempt_sha256": _sha256_file(path / "attempt.json"),
        "started_at_utc": result["started_at_utc"],
        "finished_at_utc": result["finished_at_utc"],
        "returncode": result["returncode"],
        "timed_out": result["timed_out"],
        "transport_failure": result["transport_failure"],
        "usable_response": result["usable_response"],
    }


def run_cell(
    *,
    cell_dir: Path,
    prompt: str,
    schema: Path,
    workspace: Path,
    model: str,
    provider_type: str,
    timeout_sec: int,
    transport_retries: int,
    evaluator: Callable[[str], dict[str, Any]] = _default_evaluator,
) -> dict[str, Any]:
    terminal_path = cell_dir / "cell.json"
    if terminal_path.is_file():
        return _read_json(terminal_path)
    attempts_root = cell_dir / "attempts"
    attempts_root.mkdir(parents=True, exist_ok=True)
    existing = sorted(attempts_root.glob("a*"), key=lambda path: path.name.casefold())
    if existing:
        raise ExperimentContractError(
            f"incomplete cell has existing attempts and requires manual audit: {cell_dir}"
        )
    attempts: list[tuple[Path, dict[str, Any]]] = []
    allowed_attempts = 1 + max(0, int(transport_retries))
    for attempt_number in range(1, allowed_attempts + 1):
        attempt_dir = attempts_root / f"a{attempt_number:02d}"
        result = run_attempt(
            attempt_dir=attempt_dir,
            prompt=prompt,
            schema=schema,
            workspace=workspace,
            model=model,
            provider_type=provider_type,
            timeout_sec=timeout_sec,
            evaluator=evaluator,
        )
        attempts.append((attempt_dir, result))
        # A terminal source is never replaced because of its validation outcome.
        if bool(result["usable_response"]):
            break
        if not bool(result["transport_failure"]):
            break
    selected_index = next(
        (index for index, (_path, item) in enumerate(attempts) if item["usable_response"]),
        None,
    )
    selected = attempts[selected_index][1] if selected_index is not None else None
    first = attempts[0][1]
    terminal = {
        "artifact_type": "q3_codex_cell",
        "schema_version": 1,
        "attempt_count": len(attempts),
        "attempts": [_attempt_projection(path, item) for path, item in attempts],
        "first_attempt_usable": bool(first["usable_response"]),
        "first_attempt_cli_success": bool(first["returncode"] == 0 and first["usable_response"]),
        "selected_attempt": selected_index + 1 if selected_index is not None else None,
        "usable_terminal_record": selected is not None,
        "response": selected["response"] if selected is not None else {},
        "evaluation": selected["evaluation"] if selected is not None else {},
        "provider_type": str(provider_type),
        "requested_model": str(model),
    }
    cell_dir.mkdir(parents=True, exist_ok=True)
    terminal_path.write_text(
        json.dumps(terminal, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return terminal


def _cell_dir(output_root: Path, *, model_id: str, arm: str, task_id: str, replicate: int) -> Path:
    return output_root / model_id / arm / task_id / f"r{replicate:02d}"


def run_one_shot_schedule(
    *,
    blocks: list[Block],
    tasks: list[dict[str, str]],
    output_root: Path,
    schema: Path,
    model: str,
    model_id: str,
    provider_type: str,
    timeout_sec: int,
    transport_retries: int,
) -> list[dict[str, Any]]:
    tasks_by_id = {task["id"]: task for task in tasks}
    workspace = output_root / model_id / "_isolated_workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for block in blocks:
        task = tasks_by_id[block.task_id]
        for arm in block.order:
            cell_dir = _cell_dir(
                output_root,
                model_id=model_id,
                arm=arm,
                task_id=block.task_id,
                replicate=block.replicate,
            )
            terminal = run_cell(
                cell_dir=cell_dir,
                prompt=build_prompt(task, arm=arm),
                schema=schema,
                workspace=workspace,
                model=model,
                provider_type=provider_type,
                timeout_sec=timeout_sec,
                transport_retries=transport_retries,
            )
            rows.append(
                {
                    "sequence": block.sequence,
                    "block_id": block.block_id,
                    "task_id": block.task_id,
                    "replicate": block.replicate,
                    "arm": arm,
                    "terminal": terminal,
                }
            )
            print(
                json.dumps(
                    {
                        "block_id": block.block_id,
                        "arm": arm,
                        "attempt_count": terminal["attempt_count"],
                        "usable": terminal["usable_terminal_record"],
                        "full_conformance": bool(
                            (terminal.get("evaluation") or {}).get("full_conformance")
                        ),
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                ),
                flush=True,
            )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--amendment", type=Path, default=DEFAULT_AMENDMENT)
    parser.add_argument("--tasks", type=Path, default=DEFAULT_TASKS)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--schedule", type=Path, default=DEFAULT_SCHEDULE)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--write-schedule", action="store_true")
    parser.add_argument("--seed", type=int, default=SCHEDULE_SEED)
    parser.add_argument("--model", default="")
    parser.add_argument("--model-id", default="")
    parser.add_argument("--provider-type", default="")
    parser.add_argument("--timeout-sec", type=int, default=180)
    parser.add_argument("--transport-retries", type=int, default=1)
    args = parser.parse_args(argv)

    if args.write_schedule:
        payload = write_schedule(
            args.schedule,
            protocol_path=args.protocol,
            amendment_path=args.amendment,
            tasks_path=args.tasks,
            seed=args.seed,
        )
        print(json.dumps({key: payload[key] for key in ("allocation_sha256", "block_count")}, sort_keys=True))
        return 0

    if not args.model or not args.model_id or not args.provider_type:
        parser.error("--model, --model-id, and --provider-type are required for remote execution")
    amendment = load_protocol_amendment(
        args.amendment,
        protocol_path=args.protocol,
        require_schedule_ready=True,
    )
    assert_execution_authorized(amendment, execution_kind="opaque_remote_provider")
    _protocol, tasks = load_frozen_design(protocol_path=args.protocol, tasks_path=args.tasks)
    blocks = load_schedule(
        args.schedule,
        protocol_path=args.protocol,
        amendment_path=args.amendment,
        tasks_path=args.tasks,
    )
    rows = run_one_shot_schedule(
        blocks=blocks,
        tasks=tasks,
        output_root=args.output_root.resolve(),
        schema=args.schema,
        model=str(args.model),
        model_id=str(args.model_id),
        provider_type=str(args.provider_type),
        timeout_sec=max(1, int(args.timeout_sec)),
        transport_retries=max(0, int(args.transport_retries)),
    )
    return 0 if all(row["terminal"]["usable_terminal_record"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
