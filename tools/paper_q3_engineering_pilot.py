"""Run an excluded local-model engineering pilot for the Q3 experiment chain."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import paper_local_model_experiment as local
from tools import paper_q3_experiment as q3


DEFAULT_OUTPUT_ROOT = ROOT / "output" / "paper_control_plane" / "q3_pilots"
PILOT_TASK = {
    "id": "pilot_ema_7_21_v2",
    "category": "excluded_engineering_pilot",
    "oracle_family": "trend_crossover",
    "request": (
        "Construct a daily strategy using 7-day and 21-day exponential moving averages. "
        "Enter only on an upward crossover, exit on a downward crossover, and rank by the "
        "finite normalized EMA spread."
    ),
}


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise q3.ExperimentContractError(f"JSON artifact must be an object: {path}")
    return value


def _assert_pilot_is_excluded(
    *,
    amendment: dict[str, Any],
    formal_tasks: list[dict[str, str]],
) -> None:
    pilot = amendment.get("engineering_pilot")
    if not isinstance(pilot, dict) or pilot.get("allowed_before_final_freeze") is not True:
        raise q3.ExperimentContractError("the Q3 amendment does not authorize an engineering pilot")
    if pilot.get("formal_q3_task_ids_allowed") is not False:
        raise q3.ExperimentContractError("engineering pilot task exclusion is not fail-closed")
    formal_ids = {str(task.get("id") or "") for task in formal_tasks}
    formal_requests = {str(task.get("request") or "").strip() for task in formal_tasks}
    if PILOT_TASK["id"] in formal_ids or PILOT_TASK["request"].strip() in formal_requests:
        raise q3.ExperimentContractError("engineering pilot overlaps the formal Q3 task corpus")
    if amendment.get("status") == "frozen_for_execution":
        raise q3.ExperimentContractError("new engineering pilots are prohibited after execution freeze")


def run_pilot(
    *,
    protocol_path: Path,
    amendment_path: Path,
    tasks_path: Path,
    output_root: Path,
    model_path: Path,
    model_id: str,
    model_manifest_path: Path,
    settings: local.GenerationSettings,
    generator: local.TextGenerator | None = None,
    diagnostic_evaluator: Callable[[str], dict[str, Any]] = local._evaluate_diagnostic_source,
    confirmation_evaluator: Callable[[str], dict[str, Any]] = local._evaluate_confirmation_source,
) -> dict[str, Any]:
    amendment = q3.load_protocol_amendment(
        amendment_path,
        protocol_path=protocol_path,
        require_schedule_ready=False,
    )
    q3.assert_execution_authorized(amendment, execution_kind="local_open_weight")
    _protocol, formal_tasks = q3.load_frozen_design(
        protocol_path=protocol_path,
        tasks_path=tasks_path,
    )
    _assert_pilot_is_excluded(amendment=amendment, formal_tasks=formal_tasks)
    manifest = local._validate_manifest(
        model_manifest_path,
        expected_model_id=model_id,
        expected_model_path=model_path,
        expected_decoding_settings=settings.as_manifest_payload(),
        verify_checkpoint_files=True,
    )
    manifest_hash = str(manifest["manifest_sha256"])
    campaign_root = Path(output_root).resolve() / PILOT_TASK["id"]
    model_root = campaign_root / model_id
    summary_path = model_root / "pilot_summary.json"
    if summary_path.is_file():
        existing = _read_json(summary_path)
        claimed = str(existing.get("summary_sha256") or "")
        projection = {key: value for key, value in existing.items() if key != "summary_sha256"}
        if claimed != q3._stable_hash(projection):
            raise q3.ExperimentContractError("engineering pilot summary self-hash is invalid")
        if (
            existing.get("model_manifest_sha256") != manifest_hash
            or existing.get("model_manifest_file_sha256") != q3._sha256_file(model_manifest_path)
        ):
            raise q3.ExperimentContractError("engineering pilot summary model binding differs")
        return existing

    active_generator = generator or local.TransformersGenerator(model_path, settings=settings)
    block = q3.Block(
        sequence=1,
        task_id=PILOT_TASK["id"],
        replicate=1,
        order=q3.ONE_SHOT_ARMS,
    )
    one_shot_rows = local.run_one_shot_schedule(
        blocks=[block],
        tasks=[PILOT_TASK],
        output_root=campaign_root,
        model_id=model_id,
        model_manifest_sha256=manifest_hash,
        generator=active_generator,
        evaluator=diagnostic_evaluator,
    )
    repair_rows = local.run_bounded_repairs(
        blocks=[block],
        tasks=[PILOT_TASK],
        output_root=campaign_root,
        model_id=model_id,
        model_manifest_sha256=manifest_hash,
        generator=active_generator,
        maximum_repairs=2,
        evaluator=diagnostic_evaluator,
    )
    confirmation_rows = local.run_confirmation_schedule(
        blocks=[block],
        output_root=campaign_root,
        model_id=model_id,
        model_manifest_sha256=manifest_hash,
        experiment_bindings={
            "pilot_excluded": "true",
            "pilot_runner_sha256": q3._sha256_file(Path(__file__)),
            "protocol_file_sha256": q3._sha256_file(protocol_path),
            "amendment_file_sha256": q3._sha256_file(amendment_path),
            "formal_tasks_file_sha256": q3._sha256_file(tasks_path),
            "model_manifest_file_sha256": q3._sha256_file(model_manifest_path),
        },
        evaluator=confirmation_evaluator,
    )
    summary: dict[str, Any] = {
        "artifact_type": "q3_excluded_engineering_pilot_summary",
        "schema_version": 1,
        "status": "completed_excluded",
        "included_in_confirmatory_denominator": False,
        "pilot_task": PILOT_TASK,
        "model_id": model_id,
        "model_manifest_sha256": manifest_hash,
        "model_manifest_file_sha256": q3._sha256_file(model_manifest_path),
        "pilot_runner_sha256": q3._sha256_file(Path(__file__)),
        "protocol_file_sha256": q3._sha256_file(protocol_path),
        "amendment_file_sha256_at_pilot": q3._sha256_file(amendment_path),
        "formal_tasks_file_sha256": q3._sha256_file(tasks_path),
        "decoding_settings": settings.as_manifest_payload(),
        "one_shot_rows": one_shot_rows,
        "repair_rows": repair_rows,
        "confirmation_rows": confirmation_rows,
    }
    summary["summary_sha256"] = q3._stable_hash(summary)
    local._write_json(summary_path, summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=q3.DEFAULT_PROTOCOL)
    parser.add_argument("--amendment", type=Path, default=q3.DEFAULT_AMENDMENT)
    parser.add_argument("--tasks", type=Path, default=q3.DEFAULT_TASKS)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--model-manifest", type=Path, required=True)
    parser.add_argument("--max-new-tokens", type=int, default=1400)
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--top-p", type=float, default=0.95)
    args = parser.parse_args(argv)
    settings = local.GenerationSettings(
        max_new_tokens=int(args.max_new_tokens),
        temperature=float(args.temperature),
        top_p=float(args.top_p),
    )
    summary = run_pilot(
        protocol_path=args.protocol,
        amendment_path=args.amendment,
        tasks_path=args.tasks,
        output_root=args.output_root,
        model_path=args.model_path,
        model_id=args.model_id,
        model_manifest_path=args.model_manifest,
        settings=settings,
    )
    print(
        json.dumps(
            {
                "model_id": summary["model_id"],
                "status": summary["status"],
                "summary_sha256": summary["summary_sha256"],
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
