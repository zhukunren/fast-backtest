from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.audit_complexity as audit_complexity  # noqa: E402
import tools.audit_maintainability as audit_maintainability  # noqa: E402
import tools.build_validation_protocol as build_validation_protocol  # noqa: E402
import tools.data_quality_audit as data_quality_audit  # noqa: E402
import tools.ci_smoke as ci_smoke  # noqa: E402
import tools.performance_budget as performance_budget  # noqa: E402
import tools.quality_gate as quality_gate  # noqa: E402
import tools.run_long_window_validation as run_long_window_validation  # noqa: E402
import tools.run_curated_regression as run_curated_regression  # noqa: E402
import tools.smoke_remote_install as smoke_remote_install  # noqa: E402
import tools.strategy_static_check as strategy_static_check  # noqa: E402
import tools.validate_strategy as validate_strategy  # noqa: E402


pytestmark = pytest.mark.unit


def test_validate_strategy_main_uses_lazy_loaded_deps(monkeypatch, tmp_path, capsys) -> None:
    fake_cfg = SimpleNamespace(strategy=SimpleNamespace(module="strategy_library.builtin.offline_smoke"))
    seen: dict[str, object] = {}

    class _FakeService:
        def load_protocol(self, path: str):
            seen["protocol_path"] = path
            return {"version": "1"}

        def run(
            self,
            *,
            base_cfg,
            module,
            protocol,
            output_root,
            campaign_id,
            candidate_id,
            campaign_db,
        ):
            seen["base_cfg"] = base_cfg
            seen["module"] = module
            seen["protocol"] = protocol
            seen["output_root"] = output_root
            seen["campaign_id"] = campaign_id
            seen["candidate_id"] = candidate_id
            seen["campaign_db"] = campaign_db
            return {
                "module": module,
                "protocol_version": "1",
                "summary": {"passed": True, "decision": "accept"},
                "output_root": str(tmp_path / "validation_out"),
            }

    monkeypatch.setattr(
        validate_strategy,
        "_load_validation_deps",
        lambda: (lambda *, reload=False: fake_cfg, _FakeService),
    )
    monkeypatch.setattr(
        validate_strategy.argparse.ArgumentParser,
        "parse_args",
        lambda self: SimpleNamespace(
            module="strategy_library.generated.demo",
            protocol=str(tmp_path / "protocol.json"),
            output_root=str(tmp_path / "custom_out"),
            campaign_id="campaign-001",
            candidate_id="candidate-001",
            campaign_db=str(tmp_path / "campaign.sqlite3"),
        ),
    )

    rc = validate_strategy.main()

    assert rc == 0
    assert seen["base_cfg"] is fake_cfg
    assert seen["module"] == "strategy_library.generated.demo"
    assert seen["protocol"] == {"version": "1"}
    assert seen["output_root"] == (tmp_path / "custom_out")
    assert seen["campaign_id"] == "campaign-001"
    assert seen["candidate_id"] == "candidate-001"
    assert seen["campaign_db"] == (tmp_path / "campaign.sqlite3")
    stdout = capsys.readouterr().out
    assert "decision=accept" in stdout


def test_run_curated_regression_dry_run_prints_curated_pytest_commands(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        run_curated_regression,
        "parse_args",
        lambda: SimpleNamespace(group="integration", dry_run=True, json_out=None),
    )

    rc = run_curated_regression.main()

    assert rc == 0
    lines = [line.strip() for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert lines == [run_curated_regression.format_pytest_command("integration")]


def test_run_curated_regression_references_existing_pytest_paths() -> None:
    missing = [
        path
        for paths in run_curated_regression.CURATED_GROUPS.values()
        for path in paths
        if not (run_curated_regression.ROOT / path).exists()
    ]
    assert missing == []


def test_run_curated_regression_runs_selected_groups_in_order(monkeypatch) -> None:
    seen: list[tuple[list[str], str]] = []

    class _Completed:
        returncode = 0

    monkeypatch.setattr(
        run_curated_regression,
        "parse_args",
        lambda: SimpleNamespace(group="all", dry_run=False, json_out=None),
    )

    def _fake_run(command, cwd, check, env=None):
        assert env is None
        seen.append((list(command), cwd))
        assert check is False
        return _Completed()

    monkeypatch.setattr(run_curated_regression.subprocess, "run", _fake_run)

    rc = run_curated_regression.main()

    assert rc == 0
    assert [cmd[-2] for cmd, _ in seen] == ["unit", "integration", "e2e"]
    assert [cmd for cmd, _ in seen] == [
        run_curated_regression.build_pytest_command("unit"),
        run_curated_regression.build_pytest_command("integration"),
        run_curated_regression.build_pytest_command("e2e"),
    ]
    assert all(cwd == str(ROOT) for _, cwd in seen)


def test_run_curated_regression_gate_dry_run_prints_debt_audit_perf_commands(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        run_curated_regression,
        "parse_args",
        lambda: SimpleNamespace(group="gate", dry_run=True, json_out=None),
    )

    rc = run_curated_regression.main()

    assert rc == 0
    lines = [line.strip() for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert lines == [
        run_curated_regression.format_curated_command("debt"),
        run_curated_regression.format_curated_command("research_trust"),
        run_curated_regression.format_curated_command("audit"),
        run_curated_regression.format_curated_command("maintainability"),
        run_curated_regression.format_curated_command("perf"),
        run_curated_regression.format_curated_command("hotpath"),
    ]
    assert "tests/test_strategy_validation_service.py" in lines[1]
    assert "tools/data_quality_audit.py" in lines[2]
    assert "tools/audit_maintainability.py" in lines[3]
    assert "tools/hotpath_smoke.py" in lines[5]


def test_run_curated_regression_runs_audit_as_data_quality_command(monkeypatch) -> None:
    seen: list[tuple[list[str], dict[str, str] | None]] = []

    class _Completed:
        returncode = 0

    monkeypatch.setattr(
        run_curated_regression,
        "parse_args",
        lambda: SimpleNamespace(group="audit", dry_run=False, json_out=None),
    )

    def _fake_run(command, cwd, check, env=None):
        assert cwd == str(ROOT)
        assert check is False
        seen.append((list(command), env))
        return _Completed()

    monkeypatch.setattr(run_curated_regression.subprocess, "run", _fake_run)

    rc = run_curated_regression.main()

    assert rc == 0
    assert seen[0][0] == run_curated_regression.build_group_command("audit")
    assert seen[0][1] is None


def test_run_curated_regression_runs_maintainability_audit(monkeypatch) -> None:
    seen: list[list[str]] = []

    class _Completed:
        returncode = 0

    monkeypatch.setattr(
        run_curated_regression,
        "parse_args",
        lambda: SimpleNamespace(group="maintainability", dry_run=False, json_out=None),
    )

    def _fake_run(command, cwd, check, env=None):
        assert cwd == str(ROOT)
        assert check is False
        assert env is None
        seen.append(list(command))
        return _Completed()

    monkeypatch.setattr(run_curated_regression.subprocess, "run", _fake_run)

    rc = run_curated_regression.main()

    assert rc == 0
    assert seen == [run_curated_regression.build_group_command("maintainability")]


def test_run_curated_regression_writes_json_report(monkeypatch, tmp_path) -> None:
    json_out = tmp_path / "curated_regression.json"
    seen: list[tuple[list[str], str]] = []

    class _Completed:
        returncode = 0

    monkeypatch.setattr(
        run_curated_regression,
        "parse_args",
        lambda: SimpleNamespace(group="integration", dry_run=False, json_out=str(json_out)),
    )

    def _fake_run(command, cwd, check, env=None):
        assert env is None
        seen.append((list(command), cwd))
        assert check is False
        return _Completed()

    monkeypatch.setattr(run_curated_regression.subprocess, "run", _fake_run)

    rc = run_curated_regression.main()

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 0
    assert payload["ok"] is True
    assert payload["status"] == "completed"
    assert payload["groups"][0]["name"] == "integration"
    assert payload["groups"][0]["ok"] is True
    assert seen[0][0] == run_curated_regression.build_pytest_command("integration")


def test_data_quality_audit_main_sets_validation_env_and_writes_report(monkeypatch, tmp_path) -> None:
    json_out = tmp_path / "audit.json"
    seen: dict[str, object] = {}

    class _Completed:
        returncode = 0

    def _fake_run(command, cwd, env, check):
        seen["command"] = list(command)
        seen["cwd"] = cwd
        seen["env"] = dict(env)
        assert check is False
        return _Completed()

    monkeypatch.setattr(data_quality_audit.subprocess, "run", _fake_run)

    rc = data_quality_audit.main(
        [
            "--target",
            "local-source",
            "--sample-size",
            "50",
            "--json-out",
            str(json_out),
        ]
    )

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 0
    assert seen["command"] == data_quality_audit.build_audit_command(target="local-source")
    assert seen["cwd"] == str(ROOT)
    assert seen["env"]["PYDANTIC_VALIDATE"] == "1"
    assert seen["env"]["PYDANTIC_VALIDATE_SAMPLE"] == "50"
    assert payload["ok"] is True
    assert payload["target"] == "local-source"


def test_data_quality_audit_price_frame_quality_target_writes_reports(tmp_path) -> None:
    prices_dir = tmp_path / "prices"
    prices_dir.mkdir()
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.2],
            "high": [10.5, 10.4],
            "low": [9.9, 10.0],
            "close": [10.1, 10.3],
            "volume": [1000.0, 1100.0],
        }
    ).to_csv(prices_dir / "AAA.SZ.csv", index=False)
    json_out = tmp_path / "price_quality.json"

    rc = data_quality_audit.main(
        [
            "--target",
            "price-frame-quality",
            "--input",
            str(tmp_path),
            "--json-out",
            str(json_out),
        ]
    )

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 0
    assert payload["ok"] is True
    assert payload["target"] == "price-frame-quality"
    assert payload["file_count"] == 1
    assert payload["reports"][0]["ok"] is True


def test_data_quality_audit_panel_manifest_target_writes_report(tmp_path) -> None:
    panel = tmp_path / "stock_daily.parquet"
    panel.write_bytes(b"panel-v1")
    manifest = tmp_path / "stock_daily.manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "format": "parquet",
                "schema_version": 2,
                "created_at_utc": "2026-01-01T00:00:00+00:00",
                "source": "unit",
                "output": "stock_daily.parquet",
                "file_sha256": data_quality_audit.sha256_file(panel),
                "source_config_hash": "b" * 64,
                "rows": 2,
                "stocks": 1,
                "min_trade_date": "2024-01-02",
                "max_trade_date": "2024-01-03",
                "duplicate_keys": 0,
                "columns": ["trade_date", "stock_code", "open", "high", "low", "close"],
                "symbol_coverage": [{"stock_code": "AAA.SZ", "rows": 2}],
            }
        ),
        encoding="utf-8",
    )
    json_out = tmp_path / "manifest_audit.json"

    rc = data_quality_audit.main(
        [
            "--target",
            "panel-manifest",
            "--input",
            str(manifest),
            "--json-out",
            str(json_out),
        ]
    )

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 0
    assert payload["ok"] is True
    assert payload["report"]["dataset_type"] == "panel_manifest"
    assert payload["panel_path"] == str(panel)
    assert payload["identity"]["verified"] is True


def test_data_quality_audit_panel_manifest_rejects_tampered_panel(tmp_path) -> None:
    panel = tmp_path / "stock_daily.parquet"
    panel.write_bytes(b"panel-v1")
    original_stat = panel.stat()
    manifest = tmp_path / "stock_daily.manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "format": "parquet",
                "schema_version": 2,
                "created_at_utc": "2026-01-01T00:00:00+00:00",
                "source": "unit",
                "output": str(panel),
                "file_sha256": data_quality_audit.sha256_file(panel),
                "source_config_hash": "b" * 64,
                "rows": 2,
                "stocks": 1,
                "min_trade_date": "2024-01-02",
                "max_trade_date": "2024-01-03",
                "duplicate_keys": 0,
                "columns": ["trade_date", "stock_code", "open", "high", "low", "close"],
                "symbol_coverage": [{"stock_code": "AAA.SZ", "rows": 2}],
            }
        ),
        encoding="utf-8",
    )
    panel.write_bytes(b"panel-v2")
    os.utime(panel, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    json_out = tmp_path / "manifest_audit_tampered.json"

    rc = data_quality_audit.main(
        [
            "--target",
            "panel-manifest",
            "--input",
            str(panel),
            "--json-out",
            str(json_out),
        ]
    )

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    issue_codes = {item["code"] for item in payload["report"]["issues"]}
    assert rc == 1
    assert payload["ok"] is False
    assert payload["identity"]["verified"] is False
    assert "panel_file_sha256_mismatch" in issue_codes


def test_data_quality_audit_point_in_time_target_rejects_future_rows(tmp_path) -> None:
    data_path = tmp_path / "features.csv"
    pd.DataFrame(
        {
            "trade_date": ["20240102", "20240103"],
            "available_at": ["20240102", "20240104"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
        }
    ).to_csv(data_path, index=False)
    json_out = tmp_path / "pit.json"

    rc = data_quality_audit.main(
        [
            "--target",
            "point-in-time",
            "--input",
            str(data_path),
            "--json-out",
            str(json_out),
        ]
    )

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 1
    assert payload["ok"] is False
    assert payload["report"]["issues"][0]["code"] == "future_available_at"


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


def test_smoke_remote_install_builds_testpypi_install_command() -> None:
    command = smoke_remote_install.build_install_command(
        python_exe=Path("venv") / "Scripts" / "python.exe",
        package="jshs",
        version="0.1.0a0",
        index_url=smoke_remote_install.DEFAULT_INDEX_URL,
        extra_index_url=smoke_remote_install.DEFAULT_EXTRA_INDEX_URL,
    )

    assert command[-1] == "jshs==0.1.0a0"
    assert "--index-url" in command
    assert smoke_remote_install.DEFAULT_INDEX_URL in command
    assert "--extra-index-url" in command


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
        ("trade-calendar", ("tests/test_trade_calendar_local.py", "tests/test_trade_calendar_offsets.py")),
        ("stock-basic", ("tests/test_stock_basic_local.py",)),
        ("mysql-boundary-dry-run", ("tests/test_mysql_support.py", "tests/test_read_daily_aliases.py")),
        ("price-cache-normalization", ("tests/test_price_frame_cache.py", "tests/test_runtime_cache_diagnostics.py")),
    ],
)
def test_data_quality_audit_builds_expanded_targets(target: str, expected_paths: tuple[str, ...]) -> None:
    command = data_quality_audit.build_audit_command(target=target)

    for path in expected_paths:
        assert path in command


def test_ci_smoke_runs_curated_gate_by_default(monkeypatch) -> None:
    seen: list[list[str]] = []

    def _fake_run(cmd, *, env=None):
        _ = env
        seen.append(list(cmd))
        return 0

    monkeypatch.setattr(ci_smoke, "_run", _fake_run)

    rc = ci_smoke.main([])

    assert rc == 0
    assert seen[0][:3] == [sys.executable, "-m", "compileall"]
    assert seen[1][:2] == [sys.executable, "tests/test_offline_smoke.py"]
    assert seen[2][:2] == [sys.executable, "tools/run_curated_regression.py"]
    assert seen[3][:3] == [sys.executable, "-m", "pytest"]
    assert seen[2][-2:] == ["--group", "gate"]


def test_ci_smoke_can_skip_curated_gate(monkeypatch) -> None:
    seen: list[list[str]] = []

    def _fake_run(cmd, *, env=None):
        _ = env
        seen.append(list(cmd))
        return 0

    monkeypatch.setattr(ci_smoke, "_run", _fake_run)

    rc = ci_smoke.main(["--skip-gate"])

    assert rc == 0
    assert all("tools/run_curated_regression.py" not in cmd for cmd in seen)


def test_quality_gate_dry_run_builds_quick_gate_report(tmp_path) -> None:
    json_out = tmp_path / "gate.json"

    rc = quality_gate.main(["--dry-run", "--skip-perf", "--json-out", str(json_out)])

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 0
    assert payload["status"] == "dry_run"
    step_names = [step["name"] for step in payload["steps"]]
    assert step_names == ["compile", "debt_boundary", "offline_smoke", "strategy_static", "data_quality_audit"]


def test_quality_gate_stops_on_required_step_failure(monkeypatch) -> None:
    seen: list[str] = []

    class _Completed:
        def __init__(self, returncode: int) -> None:
            self.returncode = returncode

    def _fake_run(command, cwd, check):
        assert cwd == str(ROOT)
        assert check is False
        name = "compile" if "-m" in command and "compileall" in command else "other"
        seen.append(name)
        return _Completed(1 if name == "compile" else 0)

    monkeypatch.setattr(quality_gate.subprocess, "run", _fake_run)

    payload = quality_gate.run_quality_gate(skip_perf=True)

    assert payload["ok"] is False
    assert payload["failed_step"] == "compile"
    assert seen == ["compile"]


def test_strategy_static_check_rejects_forbidden_get_config() -> None:
    source = """
from config import get_config

def trade_function(df):
    cfg = get_config()
    df = df.copy()
    df["direction"] = ""
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is False
    assert any(issue["code"] == "forbidden_global_config" for issue in report["issues"])


def test_strategy_static_check_rejects_removed_market_rank_switch() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_market_rank": True,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is False
    assert any(issue["code"] == "removed_strategy_meta_key" for issue in report["issues"])


def test_strategy_static_check_rejects_removed_market_feature_field_names() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_market_features": True,
    "market_rank_feature_col": "score",
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is False
    assert any(
        issue["code"] == "removed_strategy_meta_key" and "market_rank_feature_col" in issue["message"]
        for issue in report["issues"]
    )


def test_strategy_static_check_warns_when_strategy_limits_are_exceeded() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}
STRATEGY_LIMITS = {
    "max_indicators": 2,
    "max_conditions": 2,
    "max_rolling_window": 250,
    "max_rolling_calls": 1,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["a0"] = df["close"].rolling(500).mean()
    df["a1"] = df["close"].rolling(5).mean()
    df["a2"] = df["close"].rolling(10).mean()
    df["score"] = df["a0"].fillna(0)
    buy_cond = (df["a0"] > 0) & (df["a1"] > 0) & (df["a2"] > 0)
    sell_cond = df["score"] < 0
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")
    codes = {issue["code"] for issue in report["issues"]}

    assert report["ok"] is True
    assert "complexity_rolling_window_exceeds_limit" in codes
    assert "complexity_rolling_calls_exceeds_limit" in codes
    assert "complexity_indicator_count_exceeds_limit" in codes
    assert "complexity_condition_count_exceeds_limit" in codes


def test_strategy_static_check_accepts_panel_template_shape() -> None:
    source = """
def finalize_signals(df, buy_cond, sell_cond):
    df["buy_signal_raw"] = buy_cond
    df["sell_signal_raw"] = sell_cond
    df["direction"] = ""
    return df

def build_panel_features(panel):
    panel = panel.sort_values(["stock_code", "trade_date"]).copy()
    panel["ma5"] = panel.groupby("stock_code")["close"].transform(lambda s: s.rolling(5).mean())
    return panel

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    buy_cond = (df["ma5"] > 1).fillna(False)
    sell_cond = (df["ma5"] < 1).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert report["has_panel_features"] is True


def test_strategy_static_check_rejects_future_shift_and_negative_pct_change() -> None:
    source = """
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = df["close"].shift(periods=-1) + df["close"].pct_change(periods=-5)
    buy_cond = df["score"] > 0
    sell_cond = df["score"] < 0
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    codes = {issue["code"] for issue in report["issues"]}
    assert "future_data_shift" in codes
    assert "future_data_pct_change" in codes


def test_strategy_static_check_rejects_centered_rolling() -> None:
    source = """
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = df["close"].rolling(5, center=True).mean()
    buy_cond = df["score"] > 0
    sell_cond = df["score"] < 0
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "future_data_centered_rolling" for issue in report["issues"])


def test_strategy_static_check_rejects_board_timing_without_explicit_board_codes() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_board_timing": True,
    "require_board_member": False,
    "board_index_codes": [],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "board_timing_requires_explicit_board_codes" for issue in report["issues"])


def test_strategy_static_check_rejects_market_features_without_rank_specs() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": True,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "market_features_missing_rank_specs" for issue in report["issues"])


def test_strategy_static_check_rejects_rank_columns_when_market_features_disabled() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": False,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["market_rank"] <= 50).fillna(False)
    sell_cond = (df["market_pct_rank"] > 0.8).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is False
    assert any(issue["code"] == "market_rank_column_without_market_features" for issue in report["issues"])


def test_strategy_static_check_allows_locally_generated_rank_columns_when_market_features_disabled() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["+local_rank"],
    "use_market_features": False,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["local_rank"] = df["close"].rank()
    buy_cond = (df["local_rank"] <= 50).fillna(False)
    sell_cond = (df["local_rank"] > 80).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is True
    assert not any(issue["code"] == "market_rank_column_without_market_features" for issue in report["issues"])


def test_strategy_static_check_warns_when_market_rank_source_uses_score() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "score",
            "rank_col": "market_rank",
            "pct_col": "market_pct_rank",
            "count_col": "market_rank_count",
            "ascending": False,
        }
    ],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is True
    assert any(issue["code"] == "market_rank_feature_col_uses_final_score" for issue in report["issues"])


def test_strategy_static_check_warns_when_threshold_compares_score() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = df["close"].pct_change(20).fillna(0)
    buy_threshold = 0.7
    sell_threshold = 0.35
    buy_cond = (df["score"] >= buy_threshold).fillna(False)
    sell_cond = (df["score"] <= sell_threshold).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is True
    assert any(issue["code"] == "threshold_compares_final_score" for issue in report["issues"])


def test_strategy_static_check_warns_when_sort_spec_column_is_not_produced() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-missing_score"],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert any(issue["code"] == "sort_spec_column_not_statically_produced" for issue in report["issues"])


def test_strategy_static_check_accepts_expected_editable_layout() -> None:
    source = '''
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    # <editable id="factor_engine">
    df["factor"] = df["close"].pct_change(20)
    # </editable>
    # <editable id="ranking">
    df["score"] = df["factor"].fillna(0)
    # </editable>
    # <editable id="signal">
    buy_cond = (df["score"] > 0).fillna(False)
    sell_cond = (df["score"] < 0).fillna(False)
    # </editable>
    return df
'''

    report = strategy_static_check.check_strategy_source(
        source,
        expected_editables=("factor_engine", "ranking", "signal"),
    )

    assert report["ok"] is True
    assert not any(issue["code"] == "editable_layout_mismatch" for issue in report["issues"])


def test_strategy_static_check_rejects_unexpected_editable_layout() -> None:
    source = '''
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    # <editable id="ranking">
    df["score"] = 1.0
    # </editable>
    # <editable id="signal">
    buy_cond = (df["score"] > 0).fillna(False)
    sell_cond = (df["score"] < 0).fillna(False)
    # </editable>
    return df
'''

    report = strategy_static_check.check_strategy_source(
        source,
        expected_editables=("factor_engine", "ranking", "signal"),
    )

    assert report["ok"] is False
    assert any(issue["code"] == "editable_layout_mismatch" for issue in report["issues"])


def test_strategy_static_check_rejects_direct_standard_signal_writes_outside_guardrails() -> None:
    source = """
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    df["buy_signal_raw"] = df["close"] > df["open"]
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "direct_standard_signal_write" for issue in report["issues"])


def test_strategy_static_check_allows_signal_writes_inside_finalize_signals() -> None:
    source = """
def finalize_signals(df, buy_cond, sell_cond):
    df["buy_signal_raw"] = buy_cond
    df["sell_signal_raw"] = sell_cond
    df["direction"] = ""
    return df

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True


def test_strategy_static_check_warns_when_conditions_not_fillna_false() -> None:
    source = """
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = df["close"] > df["open"]
    sell_cond = df["close"] < df["open"]
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert any(issue["code"] == "condition_without_fillna_false" for issue in report["issues"])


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


