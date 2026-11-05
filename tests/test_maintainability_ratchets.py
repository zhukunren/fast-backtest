from __future__ import annotations

import json

import pytest

from tools import audit_complexity, audit_maintainability
from tools.audit_complexity import ComplexityRecord, evaluate_complexity
from tools.audit_maintainability import FileSizeRecord, evaluate_file_sizes


def test_complexity_batches_cover_every_file_and_preserve_hard_failures(tmp_path, monkeypatch):
    from types import SimpleNamespace

    paths = [tmp_path / "tools" / f"module_{number:03d}_with_spaces 和字符.py" for number in range(40)]
    calls = []
    monkeypatch.setattr(audit_complexity, "collect_gated_python_files", lambda *args, **kwargs: paths)
    monkeypatch.setattr(audit_complexity, "_MAX_COMMAND_CHARS", 500)

    def scan(command, **kwargs):
        assert len(audit_complexity.subprocess.list2cmdline(command).encode("utf-16-le")) // 2 <= 500
        selected = [name for name in command if name.endswith(".py")]
        calls.extend(selected)
        return SimpleNamespace(
            returncode=1,
            stderr="",
            stdout=json.dumps(
                [
                    {
                        "code": "C901",
                        "filename": str(tmp_path / name),
                        "message": "`rule` is too complex (31 > 15)",
                        "location": {"row": 1},
                    }
                    for name in selected
                ]
            ),
        )

    monkeypatch.setattr(audit_complexity.subprocess, "run", scan)
    records = audit_complexity.collect_complexity(root=tmp_path, threshold=15)
    assert calls == [path.relative_to(tmp_path).as_posix() for path in paths]
    assert len(records) == 40
    assert len(evaluate_complexity(records)["violations"]) == 40


def test_complexity_batches_reject_a_scan_error_in_a_later_batch(tmp_path, monkeypatch):
    from types import SimpleNamespace

    paths = [tmp_path / "tools" / f"module_{number:03d}.py" for number in range(40)]
    monkeypatch.setattr(audit_complexity, "collect_gated_python_files", lambda *args, **kwargs: paths)
    monkeypatch.setattr(audit_complexity, "_MAX_COMMAND_CHARS", 500)
    responses = iter(
        (
            SimpleNamespace(returncode=0, stdout="[]", stderr=""),
            SimpleNamespace(returncode=2, stdout="", stderr="scan failed"),
        )
    )
    monkeypatch.setattr(audit_complexity.subprocess, "run", lambda *args, **kwargs: next(responses))
    with pytest.raises(RuntimeError, match="scan failed"):
        audit_complexity.collect_complexity(root=tmp_path)


def test_large_file_totals_warn_on_count_and_line_growth() -> None:
    payload = evaluate_file_sizes(
        [FileSizeRecord(path="a.py", lines=700), FileSizeRecord(path="b.py", lines=600)],
        line_limit=1200,
        budgets={},
        large_file_threshold=500,
        large_file_count_budget=1,
        large_file_lines_budget=1200,
    )

    assert payload["ok"] is True
    assert payload["violations"] == []
    assert {item["kind"] for item in payload["warnings"]} == {
        "large_file_count_budget_exceeded",
        "large_file_lines_budget_exceeded",
    }


def test_large_file_improvements_need_no_budget_update() -> None:
    payload = evaluate_file_sizes(
        [FileSizeRecord(path="a.py", lines=600)],
        line_limit=1200,
        budgets={},
        large_file_threshold=500,
        large_file_count_budget=2,
        large_file_lines_budget=700,
    )

    assert payload["ok"] is True
    assert payload["violations"] == []
    assert payload["warnings"] == []


def test_advisory_complexity_warns_on_growth() -> None:
    payload = evaluate_complexity(
        [
            ComplexityRecord(path="a.py", symbol="a", complexity=20, line=1),
            ComplexityRecord(path="b.py", symbol="b", complexity=16, line=1),
        ],
        threshold=30,
        budgets={},
        advisory_threshold=15,
        advisory_count_budget=1,
        advisory_excess_budget=5,
        advisory_max_budget=19,
    )

    assert payload["ok"] is True
    assert payload["violations"] == []
    assert {item["kind"] for item in payload["warnings"]} == {
        "advisory_complexity_count_budget_exceeded",
        "advisory_complexity_excess_budget_exceeded",
        "advisory_complexity_max_budget_exceeded",
    }


def test_complexity_improvements_need_no_budget_update() -> None:
    payload = evaluate_complexity(
        [ComplexityRecord(path="a.py", symbol="a", complexity=16, line=1)],
        threshold=30,
        budgets={},
        advisory_threshold=15,
        advisory_count_budget=2,
        advisory_excess_budget=2,
        advisory_max_budget=17,
    )

    assert payload["ok"] is True
    assert payload["violations"] == []
    assert payload["warnings"] == []


@pytest.mark.parametrize(("lines", "expected_rc"), [(600, 0), (1201, 1)])
def test_file_size_cli_reports_warnings_and_preserves_hard_limit(lines, expected_rc, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(audit_maintainability, "collect_python_files", lambda root: [])
    monkeypatch.setattr(
        audit_maintainability, "measure_files", lambda paths, root: [FileSizeRecord(path="module.py", lines=lines)]
    )
    report = tmp_path / "sizes.json"

    rc = audit_maintainability.main(
        ["--large-file-count-budget", "0", "--large-file-lines-budget", "0", "--quiet", "--json-out", str(report)]
    )

    output = capsys.readouterr().out
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert rc == expected_rc
    assert "[WARN]" in output
    assert ("[FAIL]" in output) == bool(expected_rc)
    assert payload["ok"] == (expected_rc == 0)
    assert payload["warnings"]


@pytest.mark.parametrize(("complexity", "expected_rc"), [(16, 0), (31, 1)])
def test_complexity_cli_reports_warnings_and_preserves_hard_limit(
    complexity, expected_rc, monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(
        audit_complexity,
        "collect_complexity",
        lambda **kwargs: [ComplexityRecord(path="module.py", symbol="run", complexity=complexity, line=1)],
    )
    report = tmp_path / "complexity.json"

    rc = audit_complexity.main(["--advisory-count-budget", "0", "--quiet", "--json-out", str(report)])

    output = capsys.readouterr().out
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert rc == expected_rc
    assert "[WARN]" in output
    assert ("[FAIL]" in output) == bool(expected_rc)
    assert payload["ok"] == (expected_rc == 0)
    assert payload["warnings"]
