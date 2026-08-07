from __future__ import annotations

import json
from pathlib import Path

import pytest

from integrations.agent_runtime import promote


pytestmark = pytest.mark.unit


def test_promotion_target_path_and_scope_helpers_are_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(promote, "ROOT", tmp_path)
    for raw, expected in (
        ("", "validated"),
        ("VALIDATED", "validated"),
        ("strategy_library.validated", "validated"),
        ("builtin", "builtin"),
        ("strategy_library.builtin", "builtin"),
    ):
        assert promote._normalize_target(raw) == expected
    with pytest.raises(ValueError, match="unsupported promotion target"):
        promote._normalize_target("plugin")

    generated = tmp_path / "strategy_library" / "generated" / "demo.py"
    validated = tmp_path / "strategy_library" / "validated" / "demo.py"
    builtin = tmp_path / "strategy_library" / "builtin" / "demo.py"
    repo_file = tmp_path / "other.py"
    external = tmp_path.parent / "external.py"
    assert promote._path_scope(None) == "unknown"
    assert promote._path_scope(generated) == "generated"
    assert promote._path_scope(validated) == "validated"
    assert promote._path_scope(builtin) == "builtin"
    assert promote._path_scope(repo_file) == "repo"
    assert promote._path_scope(external) == "external"
    assert promote._path_is_within(external, tmp_path) is False
    assert promote._target_module_name(target="builtin", file_stem="demo") == (
        "strategy_library.builtin.demo"
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, "not_provided"),
        ("PASSED", "pass"),
        ("rejected", "fail"),
        ("not-started", "not_provided"),
        ("N/A", "not_applicable"),
        ("skipped", "not_applicable"),
        ("manual-review", "review"),
        ("planned", "review"),
        ("unexpected", "invalid"),
    ],
)
def test_evidence_status_normalization_is_explicit(raw, expected: str) -> None:
    assert promote._normalize_evidence_status(raw) == expected


def test_evidence_names_paths_and_sorted_children_are_deterministic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(promote, "ROOT", tmp_path)
    assert promote._normalize_evidence_name("offline-smoke") == "smoke"
    assert promote._normalize_evidence_name("slice") == "topn_slice"
    assert promote._normalize_evidence_name("topn") == "topn_slice"
    assert promote._normalize_evidence_name("regression") == "regression"
    with pytest.raises(ValueError, match="unsupported evidence name"):
        promote._normalize_evidence_name("unknown")

    default = tmp_path / "default"
    assert promote._resolve_repo_path(None, default=default) == default.resolve()
    assert promote._resolve_repo_path("relative.json", default=default) == (
        tmp_path / "relative.json"
    ).resolve()
    absolute = tmp_path.parent / "absolute.json"
    assert promote._resolve_repo_path(absolute, default=default) == absolute.resolve()
    assert promote._display_path(tmp_path / "inside.json") == "inside.json"
    assert promote._display_path(absolute) == str(absolute.resolve())

    assert promote._sorted_child_paths(tmp_path / "missing") == []
    file_path = tmp_path / "plain-file"
    file_path.write_text("x", encoding="utf-8")
    assert promote._sorted_child_paths(file_path) == []
    child_root = tmp_path / "children"
    child_root.mkdir()
    for name in ("z.json", "A.json"):
        (child_root / name).write_text("{}", encoding="utf-8")
    assert [path.name for path in promote._sorted_child_paths(child_root)] == ["A.json", "z.json"]


def test_evidence_mapping_item_and_ref_parsers_cover_aliases_and_errors() -> None:
    assert promote._normalize_evidence_ref_mapping(None) == {}
    assert promote._normalize_evidence_ref_mapping({"slice": None}) == {"topn_slice": ""}
    assert promote._normalize_evidence_name_set({"offline_smoke": "pass"}) == {"smoke"}
    assert promote.parse_evidence_items(["smoke=PASS", "slice=review"]) == {
        "smoke": "PASS",
        "topn_slice": "review",
    }
    assert promote.parse_evidence_ref_items(["smoke=run:abc", "topn=file:a.json"]) == {
        "smoke": "run:abc",
        "topn_slice": "file:a.json",
    }
    for parser, value, message in (
        (promote.parse_evidence_items, "smoke", "name=status"),
        (promote.parse_evidence_ref_items, "smoke", "name=ref"),
    ):
        with pytest.raises(ValueError, match=message):
            parser([value])

    with pytest.raises(ValueError, match="cannot be blank"):
        promote._parse_evidence_ref("")
    assert promote._parse_evidence_ref("run: abc ") == ("run", "abc")
    assert promote._parse_evidence_ref("file: report.json ") == ("file", "report.json")
    assert promote._parse_evidence_ref("report.log") == ("file", "report.log")
    assert promote._parse_evidence_ref("run-id") == ("run", "run-id")


def test_default_evidence_file_matching_requires_name_file_json_and_tokens(tmp_path: Path) -> None:
    topn = tmp_path / "TopN_Slice_Result.JSON"
    topn.write_text("{}", encoding="utf-8")
    regression = tmp_path / "regression.json"
    regression.write_text("{}", encoding="utf-8")
    assert promote._matches_default_evidence_file("topn_slice", topn) is True
    assert promote._matches_default_evidence_file("regression", regression) is True
    assert promote._matches_default_evidence_file("smoke", topn) is False
    assert promote._matches_default_evidence_file("unknown", topn) is False
    assert promote._matches_default_evidence_file("topn_slice", tmp_path / "missing.json") is False
    text_file = tmp_path / "topn_slice.txt"
    text_file.write_text("ok", encoding="utf-8")
    assert promote._matches_default_evidence_file("topn_slice", text_file) is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1 failed, 2 passed", "fail"),
        ("2 errors", "fail"),
        ("3 passed", "pass"),
        ("collected tests", "review"),
    ],
)
def test_pytest_text_status_inference_prioritizes_failures(text: str, expected: str) -> None:
    assert promote._infer_status_from_pytest_text(text) == expected


@pytest.mark.parametrize(
    ("name", "text", "expected"),
    [
        ("topn_slice", "TopN complete: rows=10 top=10", "pass"),
        ("topn_slice", "TopN complete: rows=9 top=10", "fail"),
        ("topn_slice", "TopN incomplete: rows=2 top=10", "fail"),
        ("topn_slice", "TopN missing: rows=0 top=10", "fail"),
        ("topn_slice", "Rows for 2025-01-02: 2", "review"),
        ("topn_slice", "No rows found", "review"),
        ("topn_slice", "unknown", "review"),
        ("regression", "2 passed", "pass"),
        ("smoke", "offline smoke passed", "pass"),
        ("smoke", "[OK] complete", "pass"),
        ("smoke", "Traceback", "fail"),
        ("smoke", "unknown", "review"),
        ("unknown", "2 passed", "review"),
    ],
)
def test_text_evidence_inference_is_specific_to_evidence_kind(
    name: str,
    text: str,
    expected: str,
) -> None:
    assert promote._infer_status_from_text(name, text) == expected


@pytest.mark.parametrize(
    ("name", "payload", "expected"),
    [
        (
            "topn_slice",
            {"rows": 10, "top": 10, "ok": True, "status": "topn_slice_ok"},
            "pass",
        ),
        (
            "topn_slice",
            {"rows": 2, "top": 10, "ok": False, "status": "topn_slice_incomplete"},
            "fail",
        ),
        ("topn_slice", {"rows": 0, "top": 10, "status": "topn_slice_missing"}, "fail"),
        ("topn_slice", {"rows": 2, "ok": True}, "not_provided"),
        ("topn_slice", {"status": "skipped"}, "not_applicable"),
        ("topn_slice", {"status": "nonsense"}, "review"),
        ("regression", {"ok": True}, "pass"),
        ("regression", {"ok": False}, "fail"),
        ("regression", {"status": "completed"}, "pass"),
        ("regression", {"status": "nonsense"}, "review"),
        ("smoke", {"ok": True}, "pass"),
        ("smoke", {"status": "failed"}, "fail"),
        ("smoke", {"status": "nonsense"}, "review"),
        ("unknown", {"ok": False}, "fail"),
        ("unknown", {"status": "planned"}, "review"),
        ("unknown", {"status": "nonsense"}, "review"),
        ("unknown", [], "review"),
    ],
)
def test_json_evidence_inference_covers_boolean_status_and_fallback(
    name: str,
    payload,
    expected: str,
) -> None:
    assert promote._infer_status_from_json(name, payload) == expected


def test_file_evidence_loader_classifies_missing_json_and_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(promote, "ROOT", tmp_path)
    missing = promote._load_evidence_from_file("smoke", "missing.json")
    assert missing["status"] == "invalid"
    assert "not found" in missing["note"]

    payload_path = tmp_path / "result.json"
    payload_path.write_text(json.dumps({"status": "completed"}), encoding="utf-8")
    loaded = promote._load_evidence_from_file("regression", "result.json")
    assert loaded["status"] == "pass"
    assert "source status=completed" in loaded["note"]

    text_path = tmp_path / "pytest.txt"
    text_path.write_text("4 passed", encoding="utf-8")
    text_loaded = promote._load_evidence_from_file("regression", str(text_path))
    assert text_loaded["status"] == "pass"
    assert text_loaded["ref_kind"] == "file"


def test_run_pack_evidence_loader_rejects_errors_wrong_kinds_and_non_smoke(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        promote,
        "load_run_pack",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("missing run")),
    )
    assert promote._load_evidence_from_run_pack("smoke", "missing")["status"] == "invalid"

    pack = {
        "run_dir": "run-dir",
        "snapshot": {
            "request": {"command": "backtest"},
            "module": "strategy.demo",
            "run_id": "run-1",
            "status": "failed",
        },
    }
    monkeypatch.setattr(promote, "load_run_pack", lambda *_args, **_kwargs: pack)
    assert promote._load_evidence_from_run_pack("regression", "run-1")["status"] == "invalid"
    assert promote._load_evidence_from_run_pack("smoke", "run-1")["status"] == "invalid"
    pack["snapshot"]["request"]["command"] = "offline-smoke"
    assert promote._load_evidence_from_run_pack("smoke", "run-1")["status"] == "fail"
    pack["snapshot"]["status"] = "completed"
    assert promote._load_evidence_from_run_pack("smoke", "run-1")["status"] == "pass"


def test_evidence_ref_loading_merging_and_checklist_cover_precedence_and_blocking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        promote,
        "_load_evidence_from_run_pack",
        lambda name, target, **_kwargs: {
            "status": "pass" if target == "good" else "invalid",
            "source": target,
            "note": "loaded",
            "ref_kind": "run",
            "ref_target": target,
        },
    )
    resolved, normalized, unmet, hints = promote._load_evidence_refs(
        {
            "smoke": {"ref": "run:good", "origin": "auto", "note": "newest"},
            "topn": "",
            "regression": "run:bad",
        }
    )
    assert normalized == {"smoke": "run:good", "topn_slice": "", "regression": "run:bad"}
    assert resolved["smoke"]["ref_origin"] == "auto"
    assert resolved["smoke"]["note"] == "loaded; newest"
    assert resolved["topn_slice"]["status"] == "invalid"
    assert set(unmet) == {"evidence_ref_invalid:topn_slice", "evidence_ref_invalid:regression"}
    assert len(hints) == 2

    merged = promote._merge_evidence_sources(
        manual_evidence={
            "smoke": "fail",
            "slice": {"status": "pass", "note": "manual"},
            "regression": "pass",
        },
        ref_evidence={
            "smoke": {"status": "pass", "source": "run"},
            "topn_slice": {"status": "review", "source": "file"},
        },
    )
    assert merged["smoke"] == {"status": "fail", "source": "run"}
    assert merged["topn_slice"] == {"status": "pass", "source": "file", "note": "manual"}
    assert merged["regression"] == "pass"
    assert promote._normalize_required_evidence(["slice", "topn", "regression"]) == [
        "topn_slice",
        "regression",
    ]

    checklist, unmet, hints = promote._build_evidence_checklist(
        evidence={
            "smoke": {"status": "invalid", "required": True},
            "topn_slice": "fail",
            "regression": "pass",
        },
        required_evidence=["topn_slice"],
    )
    assert checklist["smoke"]["blocking"] is True
    assert checklist["topn_slice"]["blocking"] is True
    assert checklist["regression"]["passed"] is True
    assert set(unmet) == {"evidence_status_invalid:smoke", "evidence_failed:topn_slice"}
    assert len(hints) == 2


def test_validation_evidence_loader_handles_absent_error_and_failed_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    absent = promote._load_validation_evidence(None)
    assert absent["present"] is False
    assert absent["loaded"] is False

    monkeypatch.setattr(
        promote,
        "load_run_pack",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("bad pack")),
    )
    error = promote._load_validation_evidence("run-1")
    assert error["loaded"] is False
    assert error["error"] == "bad pack"

    pack = {
        "run_dir": "run-dir",
        "snapshot": {"run_id": "run-1", "module": "strategy.demo", "validation_decision": "PASS"},
        "validation_summary": {
            "summary": {
                "decision": "PASS",
                "promotion_target": "strategy_library.validated",
                "required_case_failures": ["failed-case"],
                "hard_gate_failures": "bad-shape",
                "trust_failures": [],
                "preflight_failures": [],
            },
            "identity": "bad-shape",
            "preflight": {"status": "pass"},
            "research_governance": "bad-shape",
        },
    }
    monkeypatch.setattr(promote, "load_run_pack", lambda *_args, **_kwargs: pack)
    loaded = promote._load_validation_evidence("run-1")
    assert loaded["present"] is True
    assert loaded["passed"] is False
    assert loaded["required_case_failures_count"] == 1
