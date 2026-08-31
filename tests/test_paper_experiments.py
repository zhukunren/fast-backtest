from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from tools.benchmark_v1_financial_digest import (
    compare_financial_snapshots,
    write_financial_snapshot,
)
from tools.paper_experiments.common import load_protocol
from tools.paper_experiments.codex_cli_agent_workflow import (
    materialize_codex_protocol,
    parse_codex_jsonl,
)
from tools.paper_experiments.codex_cli_revalidation import (
    revalidate_codex_candidates,
)
from tools.paper_experiments.agent_workflow import (
    ARMS,
    build_agent_tasks,
    build_feedback,
    evaluate_candidate,
    normalized_trace_payload,
    run_agent_session,
)
from tools.paper_experiments.common import canonical_json_bytes, sha256_bytes
from tools.paper_experiments.build_submission_docx import (
    MAIN_HEADINGS,
    TABLE_CAPTIONS,
    TEMPLATE_SHA256,
    build_docx,
    validate_highlights,
)
from tools.paper_experiments.contracts import (
    evaluate_contract_sample,
    run_contract_experiment,
)
from tools.paper_experiments.final_strategy_replay import normalized_summary
from tools.paper_experiments.integrate_workflow_results import (
    build_replacements,
    validate_formal_report,
)
from tools.paper_experiments.performance import execute_case, prepare_case
from tools.paper_experiments.prospective_multitask_workflow import (
    classify_summary as classify_prospective_summary,
    effective_design as prospective_effective_design,
)
from tools.paper_experiments.real_workflow_scaling import (
    _replace_option,
    count_valid_quote_rows,
    summarize_window_runs,
)
from tools.paper_experiments.replay import run_replay_series
from tools.paper_experiments.synthetic import build_synthetic_panel, generator_identity
from tools.paper_experiments.workflow_comparison import (
    PREFORMAL_AMENDMENT_PATH,
)
from tools.paper_experiments.workflow_comparison_contracts import (
    arm_order_for_pair,
    build_direct_feedback,
    build_jshs_feedback,
    classify_summary,
    load_tasks,
)
from tools.paper_experiments.workflow_trace_audit import (
    audit_workflow_trace,
    categorize_user_message,
)


pytestmark = pytest.mark.external_evidence


def _tiny_case(kind: str) -> dict[str, object]:
    case: dict[str, object] = {
        "id": f"TEST_{kind.upper()}",
        "kind": kind,
        "stocks": 6,
        "dates": 8,
    }
    if kind == "selection":
        case.update({"top_n": 2, "candidate_factor": 2.0})
    if kind == "selection_end_to_end":
        case.update({"top_n": 2, "candidate_factor": 2.0})
    if kind == "quote":
        case.update({"query_stride": 3})
    return case


def test_softwarex_template_build_is_compliant_and_deterministic(tmp_path: Path) -> None:
    if not Path("output/paper_experiments/softwarex_official_template.docx").is_file():
        pytest.skip("softwarex official template not present in this workspace")
    first = tmp_path / "first.docx"
    second = tmp_path / "second.docx"
    source = Path("docs/paper_submission/softwarex_manuscript.md")

    left = build_docx(source, first, audit_output_path=None)
    right = build_docx(source, second, audit_output_path=None)

    assert left["package"]["reference_sha256"] == TEMPLATE_SHA256
    assert left["package"]["sectpr_matches_template"] is True
    assert left["package"]["nonimage_relationships_preserved"] is True
    assert left["package"]["changed_preserve_only_parts"] == []
    assert left["content"]["main_body_words"] <= 4000
    assert left["content"]["abstract_words"] <= 130
    assert left["content"]["keyword_count"] <= 6
    assert left["content"]["table_count"] == 6
    assert left["content"]["figure_count"] == 4
    assert left["content"]["highlights"]["count"] == 5
    assert left["package"]["output_sha256"] == right["package"]["output_sha256"]

    from docx import Document

    document = Document(first)
    expected_authors = "Fan Jiang; Mengyao Yu; Kunren Zhu"
    assert document.core_properties.author == expected_authors
    assert document.core_properties.last_modified_by == expected_authors
    assert document.core_properties.keywords == (
        "coding agent; agentic workflow; rule-based strategy; quantitative backtesting; "
        "first-passage development; research software"
    )
    headings = [paragraph.text.strip() for paragraph in document.paragraphs]
    assert (
        "Fan Jiang and Mengyao Yu contributed equally to this work and share first authorship."
        in headings
    )
    assert [heading for heading in MAIN_HEADINGS if heading in headings] == list(MAIN_HEADINGS)
    assert not any(__import__("re").match(r"^\d+(?:\.\d+)+\.?\s", heading) for heading in headings)
    assert [text for text in headings if text.startswith("Table ")] == list(TABLE_CAPTIONS)
    caption_paragraphs = {
        paragraph.text.strip(): paragraph for paragraph in document.paragraphs
    }
    assert all(
        caption_paragraphs[caption].paragraph_format.keep_with_next is True
        for caption in TABLE_CAPTIONS
    )
    assert [row.cells[0].text.strip() for row in document.tables[0].rows] == [
        "Nr",
        "C1",
        "C2",
        "C3",
        "C4",
        "C5",
        "C6",
        "C7",
        "C8",
    ]
    with zipfile.ZipFile(first) as package:
        footer = package.read("word/footer2.xml").decode("utf-8")
        assert "PAGE" in footer
        assert "w:lnNumType" in package.read("word/document.xml").decode("utf-8")
    declarations_index = headings.index("Declarations")
    references_index = headings.index("References")
    declaration_paragraphs = document.paragraphs[declarations_index + 1 : references_index]
    assert all(
        paragraph._p.pPr is None or paragraph._p.pPr.numPr is None
        for paragraph in declaration_paragraphs
        if paragraph.style.name == "Heading 1"
    )


def test_softwarex_highlights_follow_elsevier_limits() -> None:
    result = validate_highlights()
    assert result["count"] == 5
    assert max(result["character_counts"]) <= 85


def test_snapshot_exposes_cache_disabled_reproduction_entry_points(
    tmp_path: Path,
) -> None:
    from tools.paper_experiments.audit_research_snapshot import REQUIRED_FILES
    from tools.paper_experiments.build_research_snapshot import (
        DOC_FILES,
        REPRODUCTION_TOOL_FILES,
        REPRODUCTION_PROTOCOL,
        ROOT_FILES,
        _write_offline_workflow,
        _write_reproduction_guide,
    )

    _write_reproduction_guide(tmp_path)
    _write_offline_workflow(tmp_path)

    guide = tmp_path / "REPRODUCING.md"
    workflow = tmp_path / ".github/workflows/research-snapshot-offline.yml"
    assert REPRODUCTION_PROTOCOL in DOC_FILES
    assert "tools/run_paper_experiments.py" in REPRODUCTION_TOOL_FILES
    assert "CITATION.cff" in ROOT_FILES
    assert guide.read_bytes() == Path(REPRODUCTION_PROTOCOL).read_bytes()
    workflow_text = workflow.read_text(encoding="utf-8")
    assert "Research snapshot local-price verification" in workflow_text
    assert "TUSHARE_TOKEN: ${{ secrets.TUSHARE_TOKEN }}" not in workflow_text
    assert "local-price smoke" in workflow_text
    assert 'PYTHONDONTWRITEBYTECODE: "1"' in workflow_text
    assert "python -B -m pytest" in workflow_text
    assert "-p no:cacheprovider" in workflow_text
    assert "python -B tools/paper_experiments/audit_research_snapshot.py" in workflow_text
    assert {
        ".github/workflows/research-snapshot-offline.yml",
        "CITATION.cff",
        "REPRODUCING.md",
        REPRODUCTION_PROTOCOL,
        "tools/run_paper_experiments.py",
    }.issubset(REQUIRED_FILES)
    citation = Path("CITATION.cff").read_text(encoding="utf-8")
    assert "Fan Jiang" not in citation
    assert "family-names: Jiang" in citation
    assert "https://orcid.org/0009-0000-2023-4187" in citation


def test_snapshot_path_scrubber_preserves_relative_text_and_redacts_absolute_paths() -> None:
    from tools.paper_experiments.build_research_snapshot import (
        ROOT_NATIVE,
        ROOT_POSIX,
        _scrub_string,
    )

    assert _scrub_string("strategy_library/generated/example.py") == (
        "strategy_library/generated/example.py"
    )
    assert _scrub_string("https://example.com/reproducing") == (
        "https://example.com/reproducing"
    )
    assert _scrub_string(f'"{ROOT_NATIVE}\\report.json"') == (
        '"<WORKSPACE>\\report.json"'
    )
    assert _scrub_string(f'"{ROOT_POSIX}/report.json"') == (
        '"<WORKSPACE>/report.json"'
    )
    windows_separator = chr(92)
    windows_absolute = (
        f'"C:{windows_separator}Users{windows_separator}analyst'
        f'{windows_separator}report.json"'
    )
    assert _scrub_string(windows_absolute) == (
        '"<REDACTED_PATH>"'
    )
    assert _scrub_string('"/tmp/research/report.json"') == (
        '"<REDACTED_PATH>"'
    )


def test_frozen_protocol_and_synthetic_panel_are_deterministic() -> None:
    protocol, _path, digest = load_protocol()
    case = _tiny_case("index")
    first = build_synthetic_panel(case, protocol["synthetic_panel"])
    second = build_synthetic_panel(case, protocol["synthetic_panel"])

    pd.testing.assert_frame_equal(first, second, check_exact=True)
    assert len(digest) == 64
    assert generator_identity(case, protocol["synthetic_panel"]) == generator_identity(
        case,
        protocol["synthetic_panel"],
    )
    assert not first.duplicated(["stock_code", "trade_date"]).any()
    assert (first["low"] <= first[["open", "close"]].min(axis=1)).all()
    assert (first["high"] >= first[["open", "close"]].max(axis=1)).all()


def test_reference_and_panel_cases_have_exact_digest_parity(tmp_path: Path) -> None:
    protocol, _path, _digest = load_protocol()
    for kind in ("index", "selection", "quote"):
        case = _tiny_case(kind)
        frame = build_synthetic_panel(case, protocol["synthetic_panel"])
        reference = execute_case(
            prepare_case(frame, case, mode="reference"),
            case,
            mode="reference",
        )
        panel = execute_case(
            prepare_case(frame, case, mode="panel_native"),
            case,
            mode="panel_native",
        )
        left = write_financial_snapshot(reference, tmp_path / kind / "reference")
        right = write_financial_snapshot(panel, tmp_path / kind / "panel")
        comparison = compare_financial_snapshots(
            tmp_path / kind / "reference" / "manifest.json",
            tmp_path / kind / "panel" / "manifest.json",
        )

        assert left["digest"] == right["digest"]
        assert comparison["equal"] is True
    assert comparison["first_difference"] is None


def test_end_to_end_selection_has_exact_digest_parity(tmp_path: Path) -> None:
    protocol_path = Path("tools/paper_experiments/protocol_agent_study.json")
    protocol, _path, _digest = load_protocol(protocol_path)
    case = _tiny_case("selection_end_to_end")
    frame = build_synthetic_panel(case, protocol["synthetic_panel"])
    reference = execute_case(
        prepare_case(frame, case, mode="reference"), case, mode="reference"
    )
    panel = execute_case(
        prepare_case(frame, case, mode="panel_native"), case, mode="panel_native"
    )
    write_financial_snapshot(reference, tmp_path / "reference")
    write_financial_snapshot(panel, tmp_path / "panel")
    comparison = compare_financial_snapshots(
        tmp_path / "reference" / "manifest.json",
        tmp_path / "panel" / "manifest.json",
    )
    assert comparison["equal"] is True


def test_final_strategy_normalized_summary_excludes_runtime_noise() -> None:
    base = {
        "ok": True,
        "status": "completed",
        "objective": {"passed": True},
        "metrics": {
            "cum_return": 5.0,
            "duration_sec": 1.0,
            "stage_timings_sec": {"engine": 0.5},
        },
        "identity": {
            "strategy_module": "strategy_library.generated.example",
            "strategy_source_sha256": "source",
        },
        "compiled_plan": {
            "compiled_plan_hash": "plan",
            "config_hash": "config",
            "strategy_spec_hash": "spec",
            "path": "variable-path",
        },
        "universe": {
            "metadata": {"resolved_count": 2},
            "stock_code_hash": "universe",
            "stock_code_list": ["300001.SZ", "688001.SH"],
        },
        "contract_check": {"ok": True, "status": "warn"},
        "static_check": {"ok": True, "path": "variable-path"},
        "stages": {
            name: {"status": "pass"}
            for name in (
                "compile",
                "framework",
                "precheck",
                "security",
                "static_diagnostics",
            )
        },
    }
    changed = json.loads(json.dumps(base))
    changed["metrics"]["duration_sec"] = 999.0
    changed["metrics"]["stage_timings_sec"] = {"engine": 888.0}
    changed["compiled_plan"]["path"] = "other-path"
    changed["compiled_plan"]["compiled_plan_hash"] = "other-plan"
    changed["compiled_plan"]["config_hash"] = "other-config"
    changed["static_check"]["path"] = "other-path"

    assert normalized_summary(base) == normalized_summary(changed)
    changed["compiled_plan"]["strategy_spec_hash"] = "other-spec"
    assert normalized_summary(base) != normalized_summary(changed)


def test_real_workflow_scaling_helpers_preserve_measurement_contract(
    tmp_path: Path,
) -> None:
    arguments = [
        "tool.py",
        "--start-time",
        "20210101",
        "--end-time",
        "20251231",
    ]
    replaced = _replace_option(arguments, "--start-time", "20250101")
    assert replaced == [
        "tool.py",
        "--start-time",
        "20250101",
        "--end-time",
        "20251231",
    ]
    assert arguments[2] == "20210101"

    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2024-12-31", "2025-01-02", "2025-01-03", "2025-01-03"]
            ),
            "stock_code": ["300001.SZ", "300001.SZ", "300001.SZ", "688001.SH"],
            "open": [1.0, 1.0, float("nan"), 1.0],
            "high": [1.0, 1.0, 1.0, 1.0],
            "low": [1.0, 1.0, 1.0, 1.0],
            "close": [1.0, 1.0, 1.0, 1.0],
            "volume": [1.0, 1.0, 1.0, 1.0],
        }
    )
    panel_path = tmp_path / "panel.parquet"
    frame.to_parquet(panel_path, index=False)
    target_rows = count_valid_quote_rows(
        panel_path,
        stock_codes=["300001.SZ"],
        start_time="20250101",
        end_time="20251231",
    )
    context_rows = count_valid_quote_rows(
        panel_path,
        stock_codes=["300001.SZ", "688001.SH"],
        start_time="20240101",
        end_time="20251231",
    )
    assert target_rows == 1
    assert context_rows == 3

    runs = [
        {
            "wall_sec": 2.0,
            "process_tree_peak_rss_bytes": 100.0,
            "summary_duration_sec": 1.5,
            "target_trade_days": 240,
            "normalized_digest": "same",
            "stage_timings_sec": {"panel_load": 0.5},
        },
        {
            "wall_sec": 4.0,
            "process_tree_peak_rss_bytes": 200.0,
            "summary_duration_sec": 3.5,
            "target_trade_days": 240,
            "normalized_digest": "same",
            "stage_timings_sec": {"panel_load": 1.5},
        },
        {
            "wall_sec": 3.0,
            "process_tree_peak_rss_bytes": 150.0,
            "summary_duration_sec": 2.5,
            "target_trade_days": 240,
            "normalized_digest": "same",
            "stage_timings_sec": {"panel_load": 1.0},
        },
    ]
    summary = summarize_window_runs(
        runs,
        target_quote_rows=900,
        context_quote_rows=1200,
    )
    assert summary["exact_digest_count"] == 1
    assert summary["wall_sec"]["median"] == 3.0
    assert summary["target_quote_rows_per_wall_sec"]["median"] == 300.0
    assert summary["stage_timings_sec"]["panel_load"]["median"] == 1.0


def test_each_contract_family_detects_fault_and_accepts_clean_control() -> None:
    protocol, _path, _digest = load_protocol()
    for family in protocol["contracts"]["families"]:
        fault = evaluate_contract_sample(str(family), is_fault=True, index=0)
        clean = evaluate_contract_sample(str(family), is_fault=False, index=0)

        assert fault["baseline"]["detected"] is False, fault
        assert fault["treatment"]["detected"] is True, fault
        assert clean["baseline"]["detected"] is False, clean
        assert clean["treatment"]["detected"] is False, clean


def test_full_contract_matrix_is_complete(tmp_path: Path) -> None:
    report = run_contract_experiment(
        protocol_path=None,
        output_dir=tmp_path / "contracts",
    )

    assert report["valid"] is True, report["failures"]
    assert report["completed_sample_count"] == 162
    assert report["summary"]["overall"]["treatment"]["true_positive"] == 108
    assert report["summary"]["overall"]["treatment"]["false_positive"] == 0


def test_replay_digest_is_exact_across_two_pilot_repeats(tmp_path: Path) -> None:
    report = run_replay_series(
        protocol_path=None,
        output_dir=tmp_path / "replay",
        environment_label="pytest",
        repeats_override=2,
        case_ids=("K3_SELECTION_MEDIUM",),
    )

    assert report["valid"] is True
    assert report["mode"] == "pilot"
    assert report["exact_digest_count"] == 1
    assert len(str(report["normalized_digest"])) == 64


def test_agent_workflow_tasks_have_hidden_oracles_and_equivalent_feedback() -> None:
    tasks = build_agent_tasks()
    assert len(tasks) == 18
    assert len({task.identity for task in tasks}) == len(tasks)
    assert all(not evaluate_candidate(task, task.initial_source)["passed"] for task in tasks)
    assert all(evaluate_candidate(task, task.reference_source)["passed"] for task in tasks)
    for task in tasks:
        structured = build_feedback(task.initial_source, arm="contract_json")
        rendered = build_feedback(task.initial_source, arm="contract_text")
        assert structured["status"] == "fail"
        assert rendered["status"] == "fail"
        structured_codes = [item["code"] for item in structured["issues"]]
        assert all(code in task.expected_issue_codes for code in structured_codes)
        assert "Issue code=" in str(rendered["rendered_text"])
    assert ARMS == ("contract_json", "contract_text", "compile_only")


def test_agent_trace_digest_excludes_timing_but_binds_model_output() -> None:
    task = build_agent_tasks()[0]

    class FixedGenerator:
        def __init__(self, wall_sec: float) -> None:
            self.wall_sec = wall_sec

        def generate(self, *, system_prompt: str, user_prompt: str) -> dict[str, object]:
            assert system_prompt
            assert task.task_id in user_prompt
            return {
                "raw_output": f"```python\n{task.reference_source}```",
                "input_tokens": 101,
                "output_tokens": 202,
                "wall_sec": self.wall_sec,
            }

    left = run_agent_session(
        task=task,
        arm="contract_json",
        generator=FixedGenerator(1.0),
        max_iterations=2,
    )
    right = run_agent_session(
        task=task,
        arm="contract_json",
        generator=FixedGenerator(999.0),
        max_iterations=2,
    )
    left_trace = normalized_trace_payload([left])
    right_trace = normalized_trace_payload([right])
    assert sha256_bytes(canonical_json_bytes(left_trace)) == sha256_bytes(
        canonical_json_bytes(right_trace)
    )
    assert left_trace["sessions"][0]["iterations"][0]["raw_output_sha256"]
    assert "wall_sec" not in canonical_json_bytes(left_trace).decode("utf-8")


def test_agent_study_protocol_declares_primary_endpoint() -> None:
    protocol, _path, digest = load_protocol(
        Path("tools/paper_experiments/protocol_agent_study.json")
    )
    assert len(digest) == 64
    config = protocol["agent_workflow"]
    assert config["task_count"] == 18
    assert config["primary_comparison"] == "contract_json versus compile_only paired by task"
    assert "K6_SELECTION_END_TO_END_MEDIUM" in {
        str(case["id"]) for case in protocol["performance"]["cases"]
    }


def test_codex_cli_overlay_materializes_a_separate_protocol(tmp_path: Path) -> None:
    protocol, digest = materialize_codex_protocol(
        base_protocol_path=Path("tools/paper_experiments/protocol_agent_study.json"),
        overlay_path=Path(
            "tools/paper_experiments/protocol_codex_cli_agent_study_overlay.json"
        ),
        output_path=tmp_path / "derived_protocol.json",
        provider_base_url="https://relay.example.test/v1",
    )

    assert len(digest) == 64
    assert protocol["experiment_id"].endswith("20260812")
    assert protocol["agent_workflow"]["task_count"] == 18
    runtime = protocol["codex_cli_runtime"]
    assert runtime["model"] == "gpt-5.6-sol"
    assert runtime["reasoning_effort"] == "none"
    assert runtime["provider_transport"] == "https"
    assert len(runtime["provider_base_url_sha256"]) == 64
    assert "relay.example.test" not in (tmp_path / "derived_protocol.json").read_text(
        encoding="utf-8"
    )


def test_codex_jsonl_parser_extracts_usage_and_completed_items() -> None:
    payload = "\n".join(
        [
            '{"type":"thread.started","thread_id":"thread-1"}',
            '{"type":"item.completed","item":{"type":"agent_message"}}',
            (
                '{"type":"turn.completed","usage":{"input_tokens":101,'
                '"cached_input_tokens":7,"output_tokens":23,'
                '"reasoning_output_tokens":0}}'
            ),
        ]
    )

    parsed = parse_codex_jsonl(payload)

    assert parsed["thread_id"] == "thread-1"
    assert parsed["completed_item_types"] == ["agent_message"]
    assert parsed["usage"]["input_tokens"] == 101


def test_codex_candidate_revalidation_uses_hidden_oracle(
    tmp_path: Path, monkeypatch
) -> None:
    task = build_agent_tasks()[0]
    report_path = tmp_path / "report.json"
    report_path.write_text(
        __import__("json").dumps(
            {
                "task_manifest_sha256": "manifest",
                "sessions": [
                    {
                        "task_id": task.task_id,
                        "task_sha256": task.identity,
                        "arm": "contract_json",
                        "final_source": task.reference_source,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "tools.paper_experiments.codex_cli_revalidation.git_identity",
        lambda: {"dirty": False, "commit": "test", "tree": "test"},
    )

    result = revalidate_codex_candidates(
        report_path=report_path,
        output_path=tmp_path / "revalidation.json",
    )

    assert result["valid"] is True
    assert result["all_oracles_passed"] is True
    assert result["all_feedback_passed"] is True


def test_workflow_comparison_protocol_freezes_distinct_pilot_and_formal_tasks() -> None:
    for required in (
        Path("output/paper_experiments/codex_longitudinal_search_20260812/iterations/iteration_0013/strategy.py"),
        Path("output/paper_experiments/codex_longitudinal_search_20260812/iterations/iteration_0005/strategy.py"),
    ):
        if not required.is_file():
            pytest.skip("workflow longitudinal evidence not present in this workspace")
    protocol, _path, digest = load_protocol(
        Path("tools/paper_experiments/protocol_workflow_comparison_20260813.json")
    )

    pilot = load_tasks(protocol, phase="pilot")
    formal = load_tasks(protocol, phase="formal")

    assert len(digest) == 64
    assert [task.source_round for task in pilot] == [13]
    assert [task.source_round for task in formal] == [5, 11, 16, 21]
    assert not ({task.source_sha256 for task in pilot} & {task.source_sha256 for task in formal})
    assert protocol["measurement_contract"]["universe"]["count"] == 1956
    assert len(protocol["measurement_contract"]["universe"]["stock_code_hash"]) == 64


def test_workflow_comparison_counterbalances_first_arm() -> None:
    orders = [
        arm_order_for_pair(task_index, repetition)
        for task_index in range(4)
        for repetition in range(1, 4)
    ]
    assert sum(order[0] == "jshs" for order in orders) == 6
    assert sum(order[0] == "direct" for order in orders) == 6
    assert all(set(order) == {"jshs", "direct"} for order in orders)
    amendment = json.loads(PREFORMAL_AMENDMENT_PATH.read_text(encoding="utf-8"))
    assert amendment["outcome_access"].startswith("No included formal outcome")


def test_workflow_comparison_classifies_three_states_and_separates_feedback() -> None:
    definitions = (
        ("cum_return", ">", 5.0),
        ("max_drawdown", "<", 0.30),
        ("actual_segment_win_rate", ">", 0.55),
    )
    base = {
        "ok": True,
        "status": "completed",
        "paper_protocol": {"universe_identity_ok": True},
        "metrics": {
            "cum_return": 4.5,
            "max_drawdown": 0.10,
            "actual_segment_win_rate": 0.60,
            "actual_segment_trade_count": 10,
            "duration_sec": 1.0,
        },
        "static_check": {"ok": True, "blocking_issues": []},
        "contract_check": {"ok": True, "status": "pass", "issues": []},
        "stages": {"framework": {"status": "pass"}},
    }
    unmet = classify_summary(base, definitions=definitions)
    passed_summary = json.loads(json.dumps(base))
    passed_summary["metrics"]["cum_return"] = 5.1
    passed = classify_summary(passed_summary, definitions=definitions)
    invalid_summary = json.loads(json.dumps(base))
    invalid_summary.update(
        {"ok": False, "status": "static_check_failed", "failure_stage": "static"}
    )
    invalid = classify_summary(invalid_summary, definitions=definitions)

    assert unmet["state"] == "Unmet"
    assert passed["state"] == "Passed"
    assert invalid["state"] == "Invalid"
    structured = build_jshs_feedback(base, unmet)
    ordinary = build_direct_feedback(base, unmet)
    assert '"state": "Unmet"' in structured
    assert "objective_checks" in structured
    assert "Unmet" not in ordinary
    assert "Cumulative return" in ordinary


def test_workflow_trace_audit_reconstructs_first_passage_case() -> None:
    if not Path("output/paper_experiments/codex_longitudinal_search_20260812/trace.json").is_file():
        pytest.skip("workflow trace evidence not present in this workspace")
    report = audit_workflow_trace()
    workflow = report["workflow_observations"]

    assert report["valid"] is True
    assert workflow["candidate_count"] == 22
    assert workflow["source_revision_count"] == 21
    assert workflow["unique_source_count"] == 22
    assert workflow["state_counts"] == {
        "Invalid": 0,
        "Unmet": 21,
        "Passed": 1,
    }
    assert workflow["first_passage_iteration"] == 22
    assert workflow["candidate_window_calendar_sec"] == pytest.approx(20093.782)
    assert workflow["recorded_backtest_wall_total_sec"] == pytest.approx(604.9162992)
    assert workflow["recorded_backtest_wall_median_sec"] == pytest.approx(
        22.15541625
    )
    assert report["session_audit"]["status"] == "not_supplied"


def test_workflow_trace_message_categories_exclude_injected_context() -> None:
    session_spec = {
        "continuation_messages": ["继续"],
        "injected_context_prefixes": ["# AGENTS.md instructions", "<environment_context>"],
    }

    assert categorize_user_message("继续", session_spec) == "continuation"
    assert (
        categorize_user_message("# AGENTS.md instructions\nbody", session_spec)
        == "injected_context"
    )
    assert categorize_user_message("Why was a tree model used?", session_spec) == "substantive"


def test_prospective_multitask_classification_uses_frozen_objectives() -> None:
    objectives = [
        {"name": "cum_return", "operator": ">", "threshold": 0.2},
        {"name": "max_drawdown", "operator": "<", "threshold": 0.35},
        {
            "name": "actual_segment_win_rate",
            "operator": ">",
            "threshold": 0.5,
        },
    ]
    summary = {
        "ok": True,
        "status": "completed",
        "metrics": {
            "cum_return": 0.21,
            "max_drawdown": 0.34,
            "actual_segment_win_rate": 0.51,
        },
    }

    state, checks = classify_prospective_summary(summary, objectives)
    assert state == "Passed"
    assert all(item["passed"] for item in checks)

    summary["metrics"]["cum_return"] = 0.2
    state, checks = classify_prospective_summary(summary, objectives)
    assert state == "Unmet"
    assert checks[0]["passed"] is False

    state, checks = classify_prospective_summary(
        {"ok": False, "status": "static_check_failed"}, objectives
    )
    assert state == "Invalid"
    assert checks == []


def test_prospective_amendment_makes_strategy_tasks_open_ended() -> None:
    protocol = json.loads(
        Path(
            "tools/paper_experiments/"
            "protocol_prospective_multitask_workflow_20260814.json"
        ).read_text(encoding="utf-8")
    )
    amendment = json.loads(
        Path(
            "tools/paper_experiments/"
            "amendment_prospective_multitask_open_ended_20260814.json"
        ).read_text(encoding="utf-8")
    )

    assert protocol["design"]["maximum_candidates_per_task"] == 8
    design = prospective_effective_design(protocol, amendment)
    assert design["maximum_candidates_per_task"] is None
    assert design["maximum_search_wall_time_sec"] is None
    assert "first valid candidate" in design["stopping_rule"]
    assert "fault isolation" in design["worker_timeout_role"]


def test_prospective_campaign_evidence_is_complete_and_sealed() -> None:
    candidates_precheck = (
        Path("output/paper_experiments/prospective_multitask_workflow_20260814/report.json"),
        Path("evidence/prospective_multitask_workflow/report.json"),
    )
    if not any(path.is_file() for path in candidates_precheck):
        pytest.skip("prospective campaign sealed evidence not present in this workspace")
    candidates = (
        Path(
            "output/paper_experiments/"
            "prospective_multitask_workflow_20260814/report.json"
        ),
        Path("evidence/prospective_multitask_workflow/report.json"),
    )
    report_path = next((path for path in candidates if path.is_file()), None)
    assert report_path is not None
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["valid"] is True
    assert report["design"]["maximum_candidates_per_task"] is None
    assert report["aggregate"] == {
        "task_count": 6,
        "terminal_task_count": 6,
        "development_pass_count": 6,
        "development_pass_rate": 1.0,
        "candidate_count": 28,
        "valid_candidate_count": 28,
        "valid_candidate_rate": 1.0,
        "median_first_passage_candidate": 4.0,
        "sealed_task_count": 6,
    }
    assert [row["first_passage_candidate"] for row in report["task_results"]] == [
        9,
        3,
        4,
        4,
        3,
        5,
    ]
    assert all(
        row["classification_against_development_thresholds"] == "Unmet"
        for row in report["sealed_results"]
    )
    assert all(
        float(row["summary"]["metrics"]["cum_return"]) < 0.0
        for row in report["sealed_results"]
    )


def test_formal_result_integration_requires_complete_counterbalanced_report() -> None:
    sessions = [
        {
            "arm": arm,
            "task_id": f"formal_round_{round_:02d}",
            "repetition": rep,
            "stop_reason": "first_passage" if arm == "jshs" and rep == 1 else "max_iterations",
            "infrastructure_failure": False,
            "codex_cli_audit": {"returncode_failures": 0},
        }
        for round_ in (5, 11, 16, 21)
        for rep in range(1, 4)
        for arm in ("jshs", "direct")
    ]
    order = []
    pairs = []
    for task_index, round_ in enumerate((5, 11, 16, 21)):
        for rep in range(1, 4):
            arms = list(arm_order_for_pair(task_index, rep))
            task_id = f"formal_round_{round_:02d}"
            order.append({"task_id": task_id, "repetition": rep, "arms": arms})
            pairs.append(
                {
                    "task_id": task_id,
                    "repetition": rep,
                    "jshs_success": rep == 1,
                    "direct_success": False,
                    "jshs_first_passage_iteration": 2 if rep == 1 else None,
                    "direct_first_passage_iteration": None,
                    "jshs_wall_sec": 100.0 + rep,
                    "direct_wall_sec": 110.0 + rep,
                }
            )
    arm_summaries = []
    for arm, passes in (("jshs", 4), ("direct", 0)):
        arm_summaries.append(
            {
                "arm": arm,
                "session_count": 12,
                "pass_count": passes,
                "within_budget_pass_rate": passes / 12,
                "pass_rate_wilson_95": [0.0, 0.5],
                "median_first_passage_iteration_successes": 2 if passes else None,
                "median_session_wall_sec": 102.0 if arm == "jshs" else 112.0,
                "candidate_count": 60,
                "valid_candidate_count": 54,
                "valid_candidate_rate": 0.9,
                "invalid_candidate_count": 6,
                "total_input_tokens": 1000,
                "total_output_tokens": 500,
            }
        )
    report = {
        "valid": True,
        "phase": "formal",
        "protocol_sha256": "8b4b50ad5a14f24ecb65089e1457c7e8bfd7c7c2f63ff8ec8a683e4b40c179ce",
        "preformal_amendment": {
            "sha256": "e817dd30a03a0780e3e892c5adcf3afd4480fed7db17b150a506279ebde5e56f"
        },
        "sessions": sessions,
        "arm_order": {"pairs": order},
        "paired_outcomes": {
            "pairs": pairs,
            "jshs_only_pass": 4,
            "direct_only_pass": 0,
            "both_pass": 0,
            "neither_pass": 8,
        },
        "arm_summaries": arm_summaries,
        "validation_failures": [],
    }
    validate_formal_report(report)
    replacements = build_replacements(report, "a" * 64)
    assert "4/12" in replacements["[[FORMAL_WORKFLOW_RESULTS_PARAGRAPH]]"]
    assert "Round 5" in replacements["[[FORMAL_WORKFLOW_PAIR_TABLE]]"]
    assert replacements["[[FORMAL_WORKFLOW_REPORT_SHA256]]"] == "a" * 64

    failed_report = json.loads(json.dumps(report))
    failed_report["sessions"][0]["codex_cli_audit"]["returncode_failures"] = 1
    with pytest.raises(ValueError, match="failed Codex generation"):
        validate_formal_report(failed_report)
