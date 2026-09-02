from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from tools import full_quality_gate
from tools.test_run_metrics import build_metrics, main, parse_junit_report


pytestmark = pytest.mark.unit


def _clean_test_identity() -> dict:
    return {
        "git": {
            "collection_ok": True,
            "commit": "abc",
            "branch": "main",
            "dirty": False,
            "status_sha256": "",
            "worktree_sha256": "",
        },
        "python": {
            "executable": "python-sha256:" + "1" * 64 + ":123",
            "executable_sha256": "1" * 64,
            "executable_size_bytes": 123,
            "implementation": "CPython",
            "version": "3.12.0",
        },
    }


def _write_report(path: Path, cases: str, *, duration: str = "1.00") -> None:
    path.write_text(
        f'<testsuites time="{duration}"><testsuite name="suite" time="{duration}">{cases}</testsuite></testsuites>',
        encoding="utf-8",
    )


def test_build_metrics_extracts_counts_failures_and_slowest_tests(tmp_path: Path) -> None:
    report = tmp_path / "single.xml"
    windows_path = "C:" + chr(92) + "Users" + chr(92) + "alice" + chr(92) + "checkout" + chr(92) + "tests" + chr(92) + "test_demo.py"
    _write_report(
        report,
        f"""
        <testcase classname="tests.test_demo" name="test_slow" file="{windows_path}" line="14" time="0.90" />
        <testcase classname="tests.test_demo" name="test_failure" file="tests/test_demo.py" line="22" time="0.25">
          <failure>Traceback in {windows_path}:22</failure>
        </testcase>
        <testcase classname="tests.test_demo" name="test_skip" file="tests/test_demo.py" line="30" time="0.10">
          <skipped />
        </testcase>
        """,
        duration="1.25",
    )

    payload = build_metrics([report], slowest_limit=2)

    assert payload["report_count"] == 1
    assert payload["case_count"] == 3
    assert payload["unique_case_count"] == 3
    assert payload["duration_sec"] == 1.25
    assert payload["counts"] == {"passed": 1, "failed": 1, "error": 0, "skipped": 1}
    assert payload["flakiness"] == {
        "status": "insufficient_replicates",
        "repeat_count": 1,
        "observed_case_count": 3,
        "flaky_case_count": None,
        "flaky_rate": None,
        "flaky_cases": [],
    }
    assert [item["nodeid"] for item in payload["slowest_tests"]] == [
        "test_demo.py::test_slow",
        "tests/test_demo.py::test_failure",
    ]
    failure = payload["failure_localization"][0]
    assert failure["nodeid"] == "tests/test_demo.py::test_failure"
    assert failure["file"] == "tests/test_demo.py"
    assert failure["line"] == 22
    assert failure["message"] == "Traceback in <host-path>"
    assert windows_path not in json.dumps(payload)


def test_build_metrics_measures_flaky_cases_across_reports(tmp_path: Path) -> None:
    first = tmp_path / "run-1.xml"
    second = tmp_path / "run-2.xml"
    _write_report(
        first,
        """
        <testcase classname="tests.test_flaky" name="test_alpha" file="tests/test_flaky.py" time="0.10" />
        <testcase classname="tests.test_flaky" name="test_beta" file="tests/test_flaky.py" time="0.20">
          <failure message="first failure" />
        </testcase>
        <testcase classname="tests.test_flaky" name="test_gamma" file="tests/test_flaky.py" time="0.30">
          <skipped />
        </testcase>
        """,
    )
    _write_report(
        second,
        """
        <testcase classname="tests.test_flaky" name="test_alpha" file="tests/test_flaky.py" time="0.11">
          <error message="second error" />
        </testcase>
        <testcase classname="tests.test_flaky" name="test_beta" file="tests/test_flaky.py" time="0.21" />
        <testcase classname="tests.test_flaky" name="test_gamma" file="tests/test_flaky.py" time="0.31">
          <skipped />
        </testcase>
        """,
    )

    payload = build_metrics([first, second])

    assert payload["counts"] == {"passed": 2, "failed": 1, "error": 1, "skipped": 2}
    assert payload["flakiness"]["status"] == "measured"
    assert payload["flakiness"]["repeat_count"] == 2
    assert payload["flakiness"]["observed_case_count"] == 3
    assert payload["flakiness"]["flaky_case_count"] == 2
    assert payload["flakiness"]["flaky_rate"] == pytest.approx(2 / 3)
    assert payload["flakiness"]["flaky_cases"] == [
        "tests/test_flaky.py::test_alpha",
        "tests/test_flaky.py::test_beta",
    ]


@pytest.mark.parametrize(
    ("contents", "message"),
    (
        ("<testsuites>", "invalid JUnit XML"),
        ("<testsuites />", "contains no testcase elements"),
    ),
)
def test_parse_junit_report_rejects_invalid_or_empty_reports(
    tmp_path: Path,
    contents: str,
    message: str,
) -> None:
    report = tmp_path / "invalid.xml"
    report.write_text(contents, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        parse_junit_report(report)


def test_metrics_cli_does_not_expose_host_path_on_invalid_report(
    tmp_path: Path,
    capsys,
) -> None:
    report = tmp_path / "empty.xml"
    report.write_text("<testsuites />", encoding="utf-8")

    assert main(["--junitxml", str(report)]) == 1
    output = capsys.readouterr().out

    assert "contains no testcase elements" in output
    assert str(tmp_path) not in output


def test_full_quality_gate_embeds_test_run_metrics_from_structured_output(
    tmp_path: Path,
    monkeypatch,
) -> None:
    junit_xml = tmp_path / "tests.xml"
    _write_report(
        junit_xml,
        '<testcase classname="tests.test_demo" name="test_ok" file="tests/test_demo.py" line="8" time="0.20" />',
        duration="0.20",
    )
    metrics_json = tmp_path / "metrics.json"
    metrics_json.write_text(json.dumps(build_metrics([junit_xml])), encoding="utf-8")
    spec = full_quality_gate.GateCommand(
        "test_run_metrics",
        (
            sys.executable,
            "tools/test_run_metrics.py",
            "--junitxml",
            str(junit_xml),
            "--json-out",
            str(metrics_json),
        ),
    )

    class _Completed:
        returncode = 0
        stdout = ""
        stderr = ""

    monkeypatch.setattr(full_quality_gate, "collect_run_identity", _clean_test_identity)
    monkeypatch.setattr(full_quality_gate, "build_gate_commands", lambda **kwargs: [spec])
    monkeypatch.setattr(full_quality_gate.subprocess, "run", lambda *args, **kwargs: _Completed())

    payload = full_quality_gate.run_full_quality_gate(profile="quick")

    assert payload["ok"] is True
    summary = payload["steps"][0]["summary"]["test_run_metrics"]
    assert summary["case_count"] == 1
    assert summary["counts"] == {"passed": 1, "failed": 0, "error": 0, "skipped": 0}
    assert summary["flakiness"]["status"] == "insufficient_replicates"


def test_full_quality_gate_rejects_nonportable_test_run_metrics(
    tmp_path: Path,
    monkeypatch,
) -> None:
    host_path = "C:" + chr(92) + "Users" + chr(92) + "alice" + chr(92) + "checkout" + chr(92) + "tests" + chr(92) + "test_demo.py"
    metrics_json = tmp_path / "metrics.json"
    metrics_json.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "ok": True,
                "report_count": 1,
                "duration_sec": 0.1,
                "case_count": 1,
                "unique_case_count": 1,
                "counts": {"passed": 1, "failed": 0, "error": 0, "skipped": 0},
                "failure_localization": [],
                "slowest_tests": [
                    {
                        "nodeid": f"{host_path}::test_ok",
                        "file": "test_demo.py",
                        "line": 8,
                        "duration_sec": 0.1,
                        "status": "passed",
                        "message": "",
                    }
                ],
                "flakiness": {
                    "status": "insufficient_replicates",
                    "repeat_count": 1,
                    "observed_case_count": 1,
                    "flaky_case_count": None,
                    "flaky_rate": None,
                    "flaky_cases": [],
                },
            }
        ),
        encoding="utf-8",
    )
    spec = full_quality_gate.GateCommand(
        "test_run_metrics",
        (
            sys.executable,
            "tools/test_run_metrics.py",
            "--junitxml",
            str(tmp_path / "tests.xml"),
            "--json-out",
            str(metrics_json),
        ),
    )

    class _Completed:
        returncode = 0
        stdout = ""
        stderr = ""

    monkeypatch.setattr(full_quality_gate, "collect_run_identity", _clean_test_identity)
    monkeypatch.setattr(full_quality_gate, "build_gate_commands", lambda **kwargs: [spec])
    monkeypatch.setattr(full_quality_gate.subprocess, "run", lambda *args, **kwargs: _Completed())

    payload = full_quality_gate.run_full_quality_gate(profile="quick")

    assert payload["ok"] is False
    assert payload["failed_step"] == "test_run_metrics"
    assert "host paths" in payload["steps"][0]["error"]
    assert str(tmp_path) not in json.dumps(payload)


def test_full_quality_gate_collects_failure_metrics_before_returning(
    tmp_path: Path,
    monkeypatch,
) -> None:
    junit_xml = tmp_path / "tests.xml"
    metrics_json = tmp_path / "metrics.json"
    full_spec = full_quality_gate.GateCommand(
        "full_v1_tests",
        (
            sys.executable,
            "-m",
            "pytest",
            "--junitxml",
            str(junit_xml),
        ),
    )
    metrics_spec = full_quality_gate.GateCommand(
        "test_run_metrics",
        (
            sys.executable,
            "tools/test_run_metrics.py",
            "--junitxml",
            str(junit_xml),
            "--json-out",
            str(metrics_json),
        ),
    )

    class _Completed:
        def __init__(self, returncode: int) -> None:
            self.returncode = returncode
            self.stdout = ""
            self.stderr = ""

    def _run(command, **kwargs):
        if "tools/test_run_metrics.py" not in command:
            _write_report(
                junit_xml,
                '<testcase classname="tests.test_demo" name="test_failure" '
                'file="tests/test_demo.py" line="12" time="0.10"><failure>boom</failure></testcase>',
                duration="0.10",
            )
            return _Completed(1)
        metrics_json.write_text(json.dumps(build_metrics([junit_xml])), encoding="utf-8")
        return _Completed(0)

    monkeypatch.setattr(full_quality_gate, "collect_run_identity", _clean_test_identity)
    monkeypatch.setattr(
        full_quality_gate,
        "build_gate_commands",
        lambda **kwargs: [full_spec, metrics_spec],
    )
    monkeypatch.setattr(full_quality_gate.subprocess, "run", _run)

    payload = full_quality_gate.run_full_quality_gate(profile="ci")

    assert payload["ok"] is False
    assert payload["failed_step"] == "full_v1_tests"
    assert [step["name"] for step in payload["steps"]] == [
        "full_v1_tests",
        "test_run_metrics",
        "worktree_stability",
    ]
    assert payload["steps"][1]["ok"] is True, payload["steps"][1].get("error")
    assert payload["steps"][1]["summary"]["test_run_metrics"]["failure_localization"][0]["nodeid"] == (
        "tests/test_demo.py::test_failure"
    )
