from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .common import sha256_file


ROOT = Path(__file__).resolve().parents[2]
EXPECTED_PROTOCOL_SHA256 = "8b4b50ad5a14f24ecb65089e1457c7e8bfd7c7c2f63ff8ec8a683e4b40c179ce"
EXPECTED_AMENDMENT_SHA256 = "e817dd30a03a0780e3e892c5adcf3afd4480fed7db17b150a506279ebde5e56f"


def _arm(report: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    for item in report.get("arm_summaries", []):
        if isinstance(item, Mapping) and item.get("arm") == name:
            return item
    raise ValueError(f"formal workflow report has no {name} arm summary")


def validate_formal_report(report: Mapping[str, Any]) -> None:
    if not bool(report.get("valid")) or report.get("phase") != "formal":
        raise ValueError("workflow report must be a valid formal report")
    if report.get("protocol_sha256") != EXPECTED_PROTOCOL_SHA256:
        raise ValueError("workflow report protocol identity is not the frozen protocol")
    amendment = report.get("preformal_amendment")
    if not isinstance(amendment, Mapping) or amendment.get("sha256") != EXPECTED_AMENDMENT_SHA256:
        raise ValueError("workflow report does not identify the preformal amendment")
    sessions = report.get("sessions")
    pairs = report.get("paired_outcomes", {}).get("pairs", [])
    if not isinstance(sessions, list) or len(sessions) != 24:
        raise ValueError("workflow report must contain 24 formal sessions")
    if not isinstance(pairs, list) or len(pairs) != 12:
        raise ValueError("workflow report must contain 12 paired outcomes")
    if report.get("validation_failures"):
        raise ValueError("workflow report contains validation failures")
    order = report.get("arm_order", {}).get("pairs", [])
    first_arms = [item.get("arms", [None])[0] for item in order if isinstance(item, Mapping)]
    if first_arms.count("jshs") != 6 or first_arms.count("direct") != 6:
        raise ValueError("workflow report arm order is not counterbalanced 6/6")
    for name in ("jshs", "direct"):
        summary = _arm(report, name)
        if int(summary.get("session_count", 0)) != 12:
            raise ValueError(f"{name} arm does not contain 12 sessions")
    for session in sessions:
        if not isinstance(session, Mapping):
            raise ValueError("workflow report contains a malformed session")
        audit = session.get("codex_cli_audit")
        if not isinstance(audit, Mapping):
            raise ValueError("workflow report session has no Codex CLI audit")
        if int(audit.get("returncode_failures", 0)):
            raise ValueError("workflow report contains failed Codex generation calls")
        if bool(session.get("infrastructure_failure")) or str(
            session.get("stop_reason", "")
        ) == "generator_failure":
            raise ValueError("workflow report contains an infrastructure-failed session")


def _percent(value: Any) -> str:
    return f"{100.0 * float(value):.1f}%"


def _iteration(value: Any) -> str:
    return "N/A" if value is None else f"{float(value):g}"


def _pass_text(success: bool, iteration: Any) -> str:
    return f"Passed at {int(iteration)}" if success else "No pass"


def build_replacements(report: Mapping[str, Any], report_sha256: str) -> dict[str, str]:
    validate_formal_report(report)
    jshs = _arm(report, "jshs")
    direct = _arm(report, "direct")
    paired = report["paired_outcomes"]

    main_paragraph = (
        f"Across 12 paired task-repetition sessions, structured JSHS feedback produced "
        f"{int(jshs['pass_count'])}/12 within-budget passes "
        f"({_percent(jshs['within_budget_pass_rate'])}), while ordinary direct feedback "
        f"produced {int(direct['pass_count'])}/12 "
        f"({_percent(direct['within_budget_pass_rate'])}). Paired outcomes were "
        f"{int(paired['jshs_only_pass'])} JSHS-only pass(es), "
        f"{int(paired['direct_only_pass'])} direct-only pass(es), "
        f"{int(paired['both_pass'])} pair(s) in which both passed, and "
        f"{int(paired['neither_pass'])} pair(s) in which neither passed. "
        f"Median session wall time was {float(jshs['median_session_wall_sec']):.1f} s "
        f"for JSHS and {float(direct['median_session_wall_sec']):.1f} s for direct feedback. "
        "These descriptive outcomes do not establish statistical or general workflow superiority."
    )

    table_lines = [
        "| Arm | Passes | Pass rate (Wilson 95%) | Median first-pass iteration | Valid candidates | Median wall (s) |",
        "| --- | ---: | --- | ---: | --- | ---: |",
    ]
    for summary in (jshs, direct):
        lower, upper = summary["pass_rate_wilson_95"]
        table_lines.append(
            "| {arm} | {passes}/12 | {rate} ({lower}-{upper}) | {iteration} | "
            "{valid}/{total} ({valid_rate}) | {wall:.1f} |".format(
                arm="JSHS" if summary["arm"] == "jshs" else "Direct",
                passes=int(summary["pass_count"]),
                rate=_percent(summary["within_budget_pass_rate"]),
                lower=_percent(lower),
                upper=_percent(upper),
                iteration=_iteration(summary["median_first_passage_iteration_successes"]),
                valid=int(summary["valid_candidate_count"]),
                total=int(summary["candidate_count"]),
                valid_rate=_percent(summary["valid_candidate_rate"]),
                wall=float(summary["median_session_wall_sec"]),
            )
        )

    order_lookup = {
        (str(item["task_id"]), int(item["repetition"])): str(item["arms"][0])
        for item in report["arm_order"]["pairs"]
    }
    pair_lines = [
        "| Task source | Rep. | First arm | JSHS outcome | JSHS wall (s) | Direct outcome | Direct wall (s) |",
        "| --- | ---: | --- | --- | ---: | --- | ---: |",
    ]
    for item in paired["pairs"]:
        task_id = str(item["task_id"])
        repetition = int(item["repetition"])
        source_round = int(task_id.rsplit("_", 1)[-1])
        first_arm = order_lookup[(task_id, repetition)]
        pair_lines.append(
            f"| Round {source_round} | {repetition} | "
            f"{'JSHS' if first_arm == 'jshs' else 'Direct'} | "
            f"{_pass_text(bool(item['jshs_success']), item['jshs_first_passage_iteration'])} | "
            f"{float(item['jshs_wall_sec']):.1f} | "
            f"{_pass_text(bool(item['direct_success']), item['direct_first_passage_iteration'])} | "
            f"{float(item['direct_wall_sec']):.1f} |"
        )

    supplement_summary = (
        f"JSHS generated {int(jshs['candidate_count'])} candidates, of which "
        f"{int(jshs['valid_candidate_count'])} were valid "
        f"({_percent(jshs['valid_candidate_rate'])}); direct feedback generated "
        f"{int(direct['candidate_count'])} candidates, of which "
        f"{int(direct['valid_candidate_count'])} were valid "
        f"({_percent(direct['valid_candidate_rate'])}). JSHS used "
        f"{int(jshs['total_input_tokens']):,} input and {int(jshs['total_output_tokens']):,} "
        f"output tokens; direct feedback used {int(direct['total_input_tokens']):,} input and "
        f"{int(direct['total_output_tokens']):,} output tokens. Successful-session median "
        f"first passage was {_iteration(jshs['median_first_passage_iteration_successes'])} "
        f"iterations for JSHS and {_iteration(direct['median_first_passage_iteration_successes'])} "
        f"for direct feedback. The report SHA-256 is `{report_sha256}`."
    )

    cover_result = (
        f"In the 12 paired outcomes, JSHS passed {int(jshs['pass_count'])} sessions and "
        f"direct feedback passed {int(direct['pass_count'])}; the manuscript reports all pairs "
        "descriptively and makes no statistical-superiority claim."
    )
    return {
        "[[FORMAL_WORKFLOW_RESULTS_PARAGRAPH]]": main_paragraph,
        "[[FORMAL_WORKFLOW_RESULTS_TABLE]]": "\n".join(table_lines),
        "[[FORMAL_WORKFLOW_PAIR_TABLE]]": "\n".join(pair_lines),
        "[[FORMAL_WORKFLOW_SUPPLEMENT_SUMMARY]]": supplement_summary,
        "[[FORMAL_COVER_LETTER_RESULT]]": cover_result,
        "[[FORMAL_WORKFLOW_REPORT_SHA256]]": report_sha256,
    }


def integrate(report_path: Path, targets: Sequence[Path]) -> None:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    replacements = build_replacements(report, sha256_file(report_path))
    for target in targets:
        text = target.read_text(encoding="utf-8")
        applied = 0
        for marker, value in replacements.items():
            count = text.count(marker)
            if count:
                text = text.replace(marker, value)
                applied += count
        if applied == 0:
            raise ValueError(f"no formal-result placeholder found in {target}")
        target.write_text(text, encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument(
        "--target",
        type=Path,
        action="append",
        default=[],
        help="Target Markdown/text file; defaults to the four submission files.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    targets = args.target or [
        ROOT / "docs" / "paper_submission" / "softwarex_manuscript.md",
        ROOT / "docs" / "paper_submission" / "supplementary_material.md",
        ROOT / "docs" / "paper_submission" / "cover_letter.md",
        ROOT / "docs" / "paper_submission" / "author_metadata_and_declarations.md",
    ]
    integrate(args.report.resolve(), [path.resolve() for path in targets])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
