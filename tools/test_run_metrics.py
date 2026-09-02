"""Extract deterministic test-run and flakiness metrics from JUnit XML."""
from __future__ import annotations

import argparse
import json
import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any


SCHEMA_VERSION = 1
DEFAULT_SLOWEST_LIMIT = 20
WINDOWS_PATH_RE = re.compile(
    r"(?i)(?:[A-Z]:[\\/]|\\\\)(?:[^\\/\r\n]+[\\/])*[^:\r\n ]+(?::\d+)?"
)
POSIX_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9:/])/(?:[^/\r\n ]+/)*[^/\r\n ]+\.py(?::\d+)?"
)


@dataclass(frozen=True, slots=True)
class TestCaseMetric:
    nodeid: str
    file: str
    line: int | None
    duration_sec: float
    status: str
    message: str


def _number(value: object, *, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if number >= 0.0 else default


def _portable_text(value: object) -> str:
    text = str(value or "").strip()
    return POSIX_PATH_RE.sub(
        "<host-path>",
        WINDOWS_PATH_RE.sub("<host-path>", text),
    )[:500]


def _portable_file(value: object) -> str:
    raw = str(value or "").strip().replace("\\", "/")
    if not raw:
        return ""
    if re.match(r"^[A-Za-z]:/", raw) or raw.startswith("//") or raw.startswith("/"):
        return PurePosixPath(raw).name
    return raw


def _line(value: object) -> int | None:
    try:
        number = int(str(value or ""))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _suite_nodes(root: ET.Element) -> list[ET.Element]:
    if root.tag.rsplit("}", 1)[-1] == "testsuite":
        return [root]
    return [node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "testsuite"]


def _case_nodes(root: ET.Element) -> list[ET.Element]:
    return [node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "testcase"]


def _case_metric(node: ET.Element) -> TestCaseMetric:
    file_name = _portable_file(node.attrib.get("file"))
    classname = _portable_text(node.attrib.get("classname"))
    name = _portable_text(node.attrib.get("name")) or "<unnamed>"
    nodeid = "::".join(part for part in (file_name or classname, name) if part)
    children = {child.tag.rsplit("}", 1)[-1]: child for child in node}
    if "error" in children:
        status = "error"
        detail = children["error"]
    elif "failure" in children:
        status = "failed"
        detail = children["failure"]
    elif "skipped" in children:
        status = "skipped"
        detail = children["skipped"]
    else:
        status = str(node.attrib.get("status") or "passed").strip().casefold()
        if status in {"failure", "failed"}:
            status = "failed"
        elif status not in {"passed", "error", "skipped"}:
            status = "passed"
        detail = None
    message = ""
    if detail is not None:
        message = _portable_text(detail.attrib.get("message") or detail.attrib.get("type") or detail.text)
    return TestCaseMetric(
        nodeid=nodeid or name,
        file=file_name,
        line=_line(node.attrib.get("line")),
        duration_sec=_number(node.attrib.get("time")),
        status=status,
        message=message,
    )


def parse_junit_report(path: str | Path) -> dict[str, Any]:
    source = Path(path).expanduser()
    source_label = source.name or "<junit-xml>"
    if not source.is_file():
        raise ValueError(f"JUnit XML does not exist: {source_label}")
    try:
        root = ET.parse(source).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ValueError(f"invalid JUnit XML {source_label}: {type(exc).__name__}") from exc
    cases = [_case_metric(node) for node in _case_nodes(root)]
    if not cases:
        raise ValueError(f"JUnit XML {source_label} contains no testcase elements")
    suites = _suite_nodes(root)
    duration = _number(root.attrib.get("time"), default=-1.0)
    if duration < 0.0:
        suite_times = [_number(node.attrib.get("time"), default=-1.0) for node in suites]
        duration = sum(value for value in suite_times if value >= 0.0)
    if duration == 0.0 and cases:
        duration = sum(case.duration_sec for case in cases)
    counts = {status: sum(case.status == status for case in cases) for status in ("passed", "failed", "error", "skipped")}
    return {
        "duration_sec": duration,
        "case_count": len(cases),
        "counts": counts,
        "cases": cases,
    }


def _case_dict(case: TestCaseMetric) -> dict[str, Any]:
    return {
        "nodeid": case.nodeid,
        "file": case.file,
        "line": case.line,
        "duration_sec": round(case.duration_sec, 6),
        "status": case.status,
        "message": case.message,
    }


def _is_nonnegative_number(value: Any) -> bool:
    return (
        type(value) in {int, float}
        and math.isfinite(float(value))
        and value >= 0
    )


def _validate_metrics_header(payload: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    if type(payload.get("schema_version")) is not int or payload.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version must be 1")
    if payload.get("ok") is not True:
        errors.append("ok must be true")
    for field in ("report_count", "case_count", "unique_case_count"):
        value = payload.get(field)
        if type(value) is not int or value <= 0:
            errors.append(f"{field} must be a positive integer")
    if not _is_nonnegative_number(payload.get("duration_sec")):
        errors.append("duration_sec must be a non-negative number")
    return errors


def _validate_metrics_counts(payload: Mapping[str, Any]) -> list[str]:
    counts = payload.get("counts")
    if not isinstance(counts, Mapping):
        return ["counts must be an object"]
    errors: list[str] = []
    values: list[int] = []
    for status in ("passed", "failed", "error", "skipped"):
        value = counts.get(status)
        if type(value) is not int or value < 0:
            errors.append(f"counts.{status} must be a non-negative integer")
        else:
            values.append(value)
    case_count = payload.get("case_count")
    if type(case_count) is int and values and sum(values) != case_count:
        errors.append("counts must add up to case_count")
    return errors


def _validate_case_metric(value: Any, *, location: str, statuses: set[str]) -> list[str]:
    if not isinstance(value, Mapping):
        return [f"{location} must be an object"]
    errors: list[str] = []
    nodeid = value.get("nodeid")
    if not isinstance(nodeid, str) or not nodeid:
        errors.append(f"{location}.nodeid must be a non-empty string")
    if not isinstance(value.get("file"), str):
        errors.append(f"{location}.file must be a string")
    line = value.get("line")
    if line is not None and (type(line) is not int or line <= 0):
        errors.append(f"{location}.line must be null or a positive integer")
    if not _is_nonnegative_number(value.get("duration_sec")):
        errors.append(f"{location}.duration_sec must be a non-negative number")
    if value.get("status") not in statuses:
        errors.append(f"{location}.status is invalid")
    if not isinstance(value.get("message"), str):
        errors.append(f"{location}.message must be a string")
    return errors


def _validate_case_list(
    payload: Mapping[str, Any],
    *,
    field: str,
    statuses: set[str],
) -> list[str]:
    values = payload.get(field)
    if not isinstance(values, list):
        return [f"{field} must be a list"]
    errors: list[str] = []
    for index, item in enumerate(values):
        errors.extend(_validate_case_metric(item, location=f"{field}[{index}]", statuses=statuses))
    return errors


def _validate_flakiness(payload: Mapping[str, Any]) -> list[str]:
    flakiness = payload.get("flakiness")
    if not isinstance(flakiness, Mapping):
        return ["flakiness must be an object"]
    errors: list[str] = []
    status = flakiness.get("status")
    if status not in {"measured", "insufficient_replicates"}:
        errors.append("flakiness.status is invalid")
    repeat_count = flakiness.get("repeat_count")
    observed_case_count = flakiness.get("observed_case_count")
    if type(repeat_count) is not int or repeat_count <= 0:
        errors.append("flakiness.repeat_count must be a positive integer")
    if type(observed_case_count) is not int or observed_case_count <= 0:
        errors.append("flakiness.observed_case_count must be a positive integer")
    flaky_cases = flakiness.get("flaky_cases")
    if not isinstance(flaky_cases, list) or any(not isinstance(item, str) or not item for item in flaky_cases):
        errors.append("flakiness.flaky_cases must be a list of non-empty strings")
    if status == "measured":
        if type(repeat_count) is int and repeat_count < 2:
            errors.append("measured flakiness requires at least two reports")
        flaky_count = flakiness.get("flaky_case_count")
        if type(flaky_count) is not int or flaky_count < 0:
            errors.append("measured flakiness requires a non-negative flaky_case_count")
        rate = flakiness.get("flaky_rate")
        if not _is_nonnegative_number(rate) or rate > 1:
            errors.append("measured flakiness requires a rate between 0 and 1")
    elif flakiness.get("flaky_case_count") is not None or flakiness.get("flaky_rate") is not None:
        errors.append("insufficient flakiness must not claim a rate or count")
    return errors


def validate_metrics_payload(payload: Mapping[str, Any]) -> list[str]:
    """Return contract violations for a serialized test-run metrics payload."""
    if not isinstance(payload, Mapping):
        return ["metrics payload must be an object"]
    errors = _validate_metrics_header(payload)
    errors.extend(_validate_metrics_counts(payload))
    errors.extend(
        _validate_case_list(
            payload,
            field="failure_localization",
            statuses={"failed", "error"},
        )
    )
    errors.extend(
        _validate_case_list(
            payload,
            field="slowest_tests",
            statuses={"passed", "failed", "error", "skipped"},
        )
    )
    errors.extend(_validate_flakiness(payload))
    return errors


def _flakiness(reports: Iterable[dict[str, Any]]) -> dict[str, Any]:
    report_list = list(reports)
    statuses: dict[str, set[str]] = {}
    for report in report_list:
        for case in report["cases"]:
            statuses.setdefault(case.nodeid, set()).add(case.status)
    flaky = sorted(
        nodeid
        for nodeid, values in statuses.items()
        if "passed" in values and values & {"failed", "error"}
    )
    repeat_count = len(report_list)
    observed = len(statuses)
    enough = repeat_count >= 2
    return {
        "status": "measured" if enough else "insufficient_replicates",
        "repeat_count": repeat_count,
        "observed_case_count": observed,
        "flaky_case_count": len(flaky) if enough else None,
        "flaky_rate": (len(flaky) / observed) if enough and observed else None,
        "flaky_cases": flaky if enough else [],
    }


def build_metrics(paths: Iterable[str | Path], *, slowest_limit: int = DEFAULT_SLOWEST_LIMIT) -> dict[str, Any]:
    sources = [Path(path) for path in paths]
    if not sources:
        raise ValueError("at least one JUnit XML report is required")
    reports = [parse_junit_report(path) for path in sources]
    cases = [case for report in reports for case in report["cases"]]
    failures = [case for case in cases if case.status in {"failed", "error"}]
    counts = {
        status: sum(report["counts"].get(status, 0) for report in reports)
        for status in ("passed", "failed", "error", "skipped")
    }
    slowest = sorted(cases, key=lambda case: (-case.duration_sec, case.nodeid.casefold()))[: max(0, int(slowest_limit))]
    return {
        "schema_version": SCHEMA_VERSION,
        "ok": True,
        "report_count": len(reports),
        "duration_sec": round(sum(report["duration_sec"] for report in reports), 6),
        "case_count": sum(report["case_count"] for report in reports),
        "unique_case_count": len({case.nodeid for case in cases}),
        "counts": counts,
        "failure_localization": [_case_dict(case) for case in failures],
        "slowest_tests": [_case_dict(case) for case in slowest],
        "flakiness": _flakiness(reports),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract test duration, failure localization, and flakiness metrics.")
    parser.add_argument("--junitxml", nargs="+", required=True, type=Path)
    parser.add_argument("--slowest", type=int, default=DEFAULT_SLOWEST_LIMIT)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        payload = build_metrics(args.junitxml, slowest_limit=args.slowest)
    except (OSError, ValueError) as exc:
        print(json.dumps({"schema_version": SCHEMA_VERSION, "ok": False, "reason": str(exc)}, ensure_ascii=True))
        return 1
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"[OK] test run metrics: reports={payload['report_count']} cases={payload['case_count']} "
        f"duration={payload['duration_sec']:.3f}s failures={len(payload['failure_localization'])} "
        f"flaky_rate={payload['flakiness']['flaky_rate']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
