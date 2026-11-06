"""Capture fixed workload and owner reports for rewrite acceptance."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from tools._support.rewrite_acceptance_capture_common import WEB_CASES
from tools._support.rewrite_acceptance_capture_offline import _capture_offline_sample, capture_owner_report
from tools._support.rewrite_acceptance_capture_offline import capture_offline_report as _capture_offline_report
from tools._support.rewrite_acceptance_capture_web_protocol import load_web_protocol, select_web_protocol_owners
from tools._support.rewrite_acceptance_capture_web_report import capture_web_protocol_pair as _capture_web_protocol_pair
from tools._support.rewrite_acceptance_capture_web_runner import _run_web_sample
from tools._support.rewrite_acceptance_compare import WEB_REPORT_KIND, WEB_REPORT_SCHEMA_VERSION


def capture_offline_report(output_path: Path, *, paired_runs: int = 15, warmup_runs: int = 1) -> dict[str, object]:
    return _capture_offline_report(
        output_path, paired_runs=paired_runs, warmup_runs=warmup_runs, sample_runner=_capture_offline_sample
    )


def capture_web_protocol_pair(
    output_path: Path,
    *,
    protocol_path: Path,
    baseline_root: Path,
    candidate_root: Path,
    requested_owners: Sequence[str] | None = None,
    cases: Sequence[str] = ("warm",),
    paired_runs: int = 3,
    financial_only: bool = False,
    extended_cases: Sequence[str] = (),
) -> dict[str, Any]:
    return _capture_web_protocol_pair(
        output_path,
        protocol_path=protocol_path,
        baseline_root=baseline_root,
        candidate_root=candidate_root,
        requested_owners=requested_owners,
        cases=cases,
        paired_runs=paired_runs,
        financial_only=financial_only,
        extended_cases=extended_cases,
        run_sample=_run_web_sample,
    )


__all__ = [
    "WEB_CASES",
    "WEB_REPORT_KIND",
    "WEB_REPORT_SCHEMA_VERSION",
    "capture_offline_report",
    "capture_owner_report",
    "capture_web_protocol_pair",
    "load_web_protocol",
    "select_web_protocol_owners",
]
