from __future__ import annotations

import re
from typing import Any

_PYTEST_SUMMARY_RE = re.compile(
    r"(?P<count>\d+)\s+(?P<status>passed|failed|skipped|xfailed|xpassed|errors?)\b",
    flags=re.IGNORECASE,
)
_COVERAGE_TOTAL_RE = re.compile(
    r"^TOTAL(?:\s+\d+){2,5}\s+(?P<percent>\d+(?:\.\d+)?)%",
    flags=re.MULTILINE,
)
_GROUPED_COVERAGE_RE = re.compile(
    r"^\[OK\] grouped coverage:\s+group=(?P<group>[a-z0-9_]+)\s+files=(?P<files>\d+)\s+"
    r"statement=(?P<statement_covered>\d+)/(?P<statement_total>\d+)\s+"
    r"\((?P<statement_percent>\d+(?:\.\d+)?)%\)\s+"
    r"branch=(?P<branch_covered>\d+)/(?P<branch_total>\d+)\s+"
    r"\((?P<branch_percent>\d+(?:\.\d+)?)%\)\s+"
    r"combined=(?P<combined_covered>\d+)/(?P<combined_total>\d+)\s+"
    r"\((?P<combined_percent>\d+(?:\.\d+)?)%\)$",
    flags=re.MULTILINE,
)
_PERF_SMOKE_RE = re.compile(
    r"\bperf_smoke\s+elapsed=(?P<elapsed>\d+(?:\.\d+)?)s\s+"
    r"compare=(?P<comparison>\d+(?:\.\d+)?)s\s+"
    r"rss=(?P<rss>\d+(?:\.\d+)?)MiB\b"
)
_PERF_TIME_BUDGET_RE = re.compile(
    r"\bwithin tolerance:\s+compare=\d+(?:\.\d+)?s\s+"
    r"baseline=(?P<baseline>\d+(?:\.\d+)?)s\s+tol=(?P<tolerance>\d+(?:\.\d+)?)%"
)
_PERF_RSS_BUDGET_RE = re.compile(
    r"\bRSS within tolerance:\s+compare=\d+(?:\.\d+)?MiB\s+"
    r"baseline=(?P<baseline>\d+(?:\.\d+)?)MiB\s+tol=(?P<tolerance>\d+(?:\.\d+)?)%"
)
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _grouped_coverage_summary(matches: list[re.Match[str]]) -> dict[str, Any]:
    grouped: dict[str, Any] = {}
    for match in matches:
        grouped[match.group("group")] = {
            "file_count": int(match.group("files")),
            "statement": {
                "covered": int(match.group("statement_covered")),
                "total": int(match.group("statement_total")),
                "percent": float(match.group("statement_percent")),
            },
            "branch": {
                "covered": int(match.group("branch_covered")),
                "total": int(match.group("branch_total")),
                "percent": float(match.group("branch_percent")),
            },
            "combined": {
                "covered": int(match.group("combined_covered")),
                "total": int(match.group("combined_total")),
                "percent": float(match.group("combined_percent")),
            },
        }
    return grouped


def summarize_command_output(stdout: str, stderr: str = "") -> dict[str, Any]:
    text = ANSI_ESCAPE_RE.sub("", "\n".join(part for part in (stdout, stderr) if part))
    pytest_counts: dict[str, int] = {}
    for match in _PYTEST_SUMMARY_RE.finditer(text):
        pytest_counts[match.group("status").casefold()] = int(match.group("count"))
    summary: dict[str, Any] = {}
    if pytest_counts:
        summary["pytest"] = pytest_counts
    coverage_matches = list(_COVERAGE_TOTAL_RE.finditer(text))
    if coverage_matches:
        summary["coverage_percent"] = float(coverage_matches[-1].group("percent"))
    grouped_matches = list(_GROUPED_COVERAGE_RE.finditer(text))
    if grouped_matches:
        summary["grouped_coverage"] = _grouped_coverage_summary(grouped_matches)
    perf_matches = list(_PERF_SMOKE_RE.finditer(text))
    if perf_matches:
        perf_match = perf_matches[-1]
        performance = {
            "elapsed_sec": float(perf_match.group("elapsed")),
            "comparison_elapsed_sec": float(perf_match.group("comparison")),
            "peak_rss_mib": float(perf_match.group("rss")),
        }
        time_budget_matches = list(_PERF_TIME_BUDGET_RE.finditer(text))
        if time_budget_matches:
            time_budget = time_budget_matches[-1]
            performance["elapsed_baseline_sec"] = float(time_budget.group("baseline"))
            performance["elapsed_tolerance_pct"] = float(time_budget.group("tolerance"))
        rss_budget_matches = list(_PERF_RSS_BUDGET_RE.finditer(text))
        if rss_budget_matches:
            rss_budget = rss_budget_matches[-1]
            performance["rss_baseline_mib"] = float(rss_budget.group("baseline"))
            performance["rss_tolerance_pct"] = float(rss_budget.group("tolerance"))
        summary["performance"] = performance
    return summary
