from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.audit_complexity as audit_complexity  # noqa: E402
import tools.audit_maintainability as audit_maintainability  # noqa: E402
import tools.build_validation_protocol as build_validation_protocol  # noqa: E402
import tools.data_quality_audit as data_quality_audit  # noqa: E402
import tools.maintainability_scope as maintainability_scope  # noqa: E402
import tools.performance_budget as performance_budget  # noqa: E402
import tools.run_long_window_validation as run_long_window_validation  # noqa: E402


pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "path",
    [
        "strategy_library/builtin/large_strategy.py",
        "strategy_library/custom/nested/large_strategy.py",
        "strategy_library/generated/large_strategy.py",
        "strategy_library/validated/large_strategy.py",
        "web/strategy_library/published/strategy.py",
    ],
)
def test_strategy_implementations_are_exempt_from_maintainability_gates(path: str) -> None:
    assert maintainability_scope.is_strategy_implementation_path(path) is True
    assert (
        maintainability_scope.is_gated_python_path(
            path,
            active_roots=audit_maintainability.ACTIVE_SOURCE_ROOTS,
        )
        is False
    )


@pytest.mark.parametrize(
    "path",
    [
        "app/strategy_validation/runner.py",
        "app/strategy_validation_service.py",
        "strategies/static_check.py",
        "strategies/templates/template.py",
        "strategies/templates/runtime.py",
        "strategies/authoring/scaffold.py",
        "strategies/spec.py",
        "tools/codex_strategy.py",
        "tools/agent_strategy_backtest.py",
        "tests/test_strategy_authoring.py",
        "tests/test_codex_strategy_runtime.py",
        "tests/test_strategy_validation_service.py",
    ],
)
def test_codex_strategy_production_surfaces_are_exempt_from_maintainability_gates(path: str) -> None:
    assert maintainability_scope.is_codex_strategy_production_path(path) is True
    assert maintainability_scope.is_gated_python_path(
        path,
        active_roots=audit_maintainability.ACTIVE_SOURCE_ROOTS,
    ) is False


@pytest.mark.parametrize(
    "path",
    [
        "web/strategy_library/published/runtime_support.py",
        "core/strategy_library/generated/not_a_strategy.py",
        "tools/generated/strategy.py",
        "strategies/base.py",
        "strategies/strategy_loader.py",
        "strategies/timing.py",
        "strategy_library/internal/deep/helper.py",
        "tests/test_strategy_protocol.py",
    ],
)
def test_framework_and_arbitrary_paths_remain_in_maintainability_gates(path: str) -> None:
    assert maintainability_scope.is_strategy_implementation_path(path) is False
    assert maintainability_scope.is_codex_strategy_production_path(path) is False
    assert maintainability_scope.is_gated_python_path(
        path,
        active_roots=audit_maintainability.ACTIVE_SOURCE_ROOTS,
    ) is True


def test_maintainability_scope_policy_keeps_legacy_reason_alias() -> None:
    policy = maintainability_scope.scope_policy()

    assert policy["reason"] == policy["strategy_implementation_reason"]
    assert policy["codex_strategy_production_exemptions"]
    assert policy["codex_strategy_production_reason"]


def test_maintainability_scope_skips_individually_inaccessible_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    readable = tmp_path / "app" / "readable.py"
    blocked = tmp_path / "app" / "blocked.py"
    readable.parent.mkdir()
    readable.write_text("value = 1\n", encoding="utf-8")
    blocked.write_text("value = 2\n", encoding="utf-8")
    original_is_file = Path.is_file

    def _is_file(path: Path) -> bool:
        if path == blocked:
            raise PermissionError("access denied")
        return original_is_file(path)

    monkeypatch.setattr(Path, "is_file", _is_file)
    monkeypatch.setattr(
        maintainability_scope.subprocess,
        "run",
        lambda *args, **kwargs: type(
            "Completed",
            (),
            {"stdout": "app/readable.py\napp/blocked.py\n"},
        )(),
    )

    assert maintainability_scope.collect_gated_python_files(
        tmp_path,
        active_roots=("app",),
    ) == [readable]


def test_maintainability_audit_detects_unbudgeted_oversize_files() -> None:
    payload = audit_maintainability.evaluate_file_sizes(
        [
            audit_maintainability.FileSizeRecord(path="web/library.py", lines=3400),
            audit_maintainability.FileSizeRecord(path="new/big_file.py", lines=1300),
        ],
        line_limit=1200,
        budgets={"web/library.py": 3600},
    )

    assert payload["ok"] is False
    assert payload["violations"] == [
        {
            "kind": "unbudgeted_oversize_file",
            "path": "new/big_file.py",
            "lines": 1300,
            "line_limit": 1200,
        }
    ]


def test_maintainability_audit_rejects_stale_budget() -> None:
    payload = audit_maintainability.evaluate_file_sizes(
        [audit_maintainability.FileSizeRecord(path="resolved.py", lines=1100)],
        line_limit=1200,
        budgets={"resolved.py": 1300},
    )

    assert payload["ok"] is False
    assert payload["stale_budget_paths"] == ["resolved.py"]
    assert payload["violations"][0]["kind"] == "stale_oversize_budget"


def test_complexity_audit_rejects_new_growth_and_stale_budgets() -> None:
    records = [
        audit_complexity.ComplexityRecord(path="core/new.py", symbol="new_hotspot", complexity=31, line=10),
        audit_complexity.ComplexityRecord(path="core/old.py", symbol="old_hotspot", complexity=42, line=20),
    ]

    payload = audit_complexity.evaluate_complexity(
        records,
        threshold=30,
        budgets={
            "core/old.py::old_hotspot": 40,
            "core/resolved.py::resolved_hotspot": 35,
        },
    )

    kinds = {item["kind"] for item in payload["violations"]}
    assert payload["ok"] is False
    assert kinds == {
        "unbudgeted_complexity",
        "complexity_budget_exceeded",
        "stale_complexity_budget",
    }


def test_long_window_validation_dry_run_writes_report(tmp_path, capsys) -> None:
    report_out = tmp_path / "long_window.json"
    profile_out = tmp_path / "profile.json"

    rc = run_long_window_validation.main(
        [
            "--case",
            "mysql_real",
            "--stock-limit",
            "10",
            "--profile-out",
            str(profile_out),
            "--json-out",
            str(report_out),
            "--dry-run",
        ]
    )

    payload = json.loads(report_out.read_text(encoding="utf-8"))
    assert rc == 0
    assert payload["ok"] is True
    assert payload["status"] == "dry_run"
    assert "tools/profile_backtest.py" in payload["profile_command"]
    assert str(profile_out) in payload["profile_command"]
    assert "dry_run" in capsys.readouterr().out


@pytest.mark.parametrize(
    "target, expected_paths",
    [
        ("trade-calendar", ("tests/test_trade_calendar_tushare.py", "tests/test_trade_calendar_offsets.py")),
        ("stock-basic", ("tests/test_stock_basic_local.py",)),
        ("mysql-boundary-dry-run", ("tests/test_mysql_support.py", "tests/test_read_daily_aliases.py")),
        (
            "panel-native-storage",
            (
                "tests/test_market_panel.py",
                "tests/test_panel_native_index.py",
                "tests/test_panel_native_quote_store.py",
            ),
        ),
    ],
)
def test_data_quality_audit_builds_expanded_targets(target: str, expected_paths: tuple[str, ...]) -> None:
    command = data_quality_audit.build_audit_command(target=target)

    for path in expected_paths:
        assert path in command


def test_performance_budget_detects_elapsed_regression() -> None:
    payload = performance_budget.evaluate_performance_budget(
        report={"comparison_elapsed_sec": 13.0},
        baseline={"comparison_elapsed_sec": 10.0},
        budget={"max_regression_pct": 20.0},
    )

    assert payload["ok"] is False
    assert payload["violations"][0]["kind"] == "elapsed_regression_exceeded"


def test_build_validation_protocol_generates_walk_forward_group_gates(tmp_path) -> None:
    out = tmp_path / "wf_protocol.json"

    rc = build_validation_protocol.main(
        [
            "--start",
            "20240101",
            "--end",
            "20240731",
            "--train-days",
            "30",
            "--test-days",
            "30",
            "--step-days",
            "30",
            "--out",
            str(out),
        ]
    )

    payload = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 0
    assert payload["cases"][0]["name"] == "base_full"
    assert any(case["name"].startswith("wf_") for case in payload["cases"])
    assert {gate["kind"] for gate in payload["gates"]} >= {"min_fraction_pass", "worst_case_threshold"}
