from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.data_quality_audit as data_quality_audit
import tools.ci_smoke as ci_smoke
import projects.factor_research.factorlab.tools.evaluate_factor as evaluate_factor
import projects.factor_research.tools.evaluate_factor as factor_project_evaluate_factor
import tools.performance_budget as performance_budget
import tools.quality_gate as quality_gate
import tools.real_backtest_acceptance_matrix as real_backtest_acceptance_matrix
import tools.run_curated_regression as run_curated_regression
import tools.strategy_static_check as strategy_static_check
import tools.validate_strategy as validate_strategy


pytestmark = pytest.mark.unit


def test_validate_strategy_main_uses_lazy_loaded_deps(monkeypatch, tmp_path, capsys) -> None:
    fake_cfg = SimpleNamespace(strategy=SimpleNamespace(module="strategies.builtin.offline_smoke"))
    seen: dict[str, object] = {}

    class _FakeService:
        def load_protocol(self, path: str):
            seen["protocol_path"] = path
            return {"version": "1"}

        def run(self, *, base_cfg, module, protocol, output_root):
            seen["base_cfg"] = base_cfg
            seen["module"] = module
            seen["protocol"] = protocol
            seen["output_root"] = output_root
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
            module="strategies.generated.demo",
            protocol=str(tmp_path / "protocol.json"),
            output_root=str(tmp_path / "custom_out"),
        ),
    )

    rc = validate_strategy.main()

    assert rc == 0
    assert seen["base_cfg"] is fake_cfg
    assert seen["module"] == "strategies.generated.demo"
    assert seen["protocol"] == {"version": "1"}
    assert seen["output_root"] == (tmp_path / "custom_out")
    stdout = capsys.readouterr().out
    assert "decision=accept" in stdout


def test_evaluate_factor_main_uses_lazy_loaded_deps(monkeypatch, tmp_path, capsys) -> None:
    fake_cfg = SimpleNamespace(
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        factors=SimpleNamespace(
            horizons=(1, 5),
            quantiles=5,
            min_cross_section_size=10,
            max_stocks_per_run=20,
            output_dir=str(tmp_path / "factor_out"),
        ),
    )
    seen: dict[str, object] = {}

    class _FakeRequest:
        def __init__(self, **kwargs) -> None:
            seen["request_kwargs"] = kwargs

    class _FakeResult:
        def to_dict(self) -> dict[str, object]:
            return {"status": "ok", "factor_ref": "factors.demo"}

    class _FakeRunner:
        def __init__(self, *, cfg) -> None:
            seen["runner_cfg"] = cfg

        def evaluate(self, request):
            seen["request_obj"] = request
            return _FakeResult()

    monkeypatch.setattr(
        evaluate_factor,
        "_load_factor_eval_deps",
        lambda: (lambda *, reload=False: fake_cfg, _FakeRequest, _FakeRunner),
    )
    monkeypatch.setattr(
        evaluate_factor.argparse.ArgumentParser,
        "parse_args",
        lambda self: SimpleNamespace(
            factor_ref="factors.demo",
            start="20240201",
            end="20240228",
            train_end="20240215",
            validation_end="20240220",
            horizons="1,10",
            quantiles=7,
            min_cross_section_size=12,
            max_stocks=30,
            n_jobs=3,
            preload_prices=True,
            progress=True,
            output_dir=str(tmp_path / "out"),
            stock=["000001.SZ", "000002.SZ"],
            register=True,
            neutralize_size=True,
            neutralize_industry=False,
        ),
    )

    rc = evaluate_factor.main()

    assert rc == 0
    assert seen["runner_cfg"] is fake_cfg
    assert seen["request_kwargs"] == {
        "factor_ref": "factors.demo",
        "start_time": "20240201",
        "end_time": "20240228",
        "horizons": (1, 10),
        "quantiles": 7,
        "min_cross_section_size": 12,
        "max_stocks": 30,
        "output_dir": str(tmp_path / "out"),
        "register": True,
        "neutralize_size": True,
        "neutralize_industry": False,
        "train_end_time": "20240215",
        "validation_end_time": "20240220",
        "limit_stock_codes": ("000001.SZ", "000002.SZ"),
        "n_jobs": 3,
        "preload_prices": True,
        "progress": True,
    }
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok"


def test_legacy_evaluate_factor_wrapper_delegates_to_factorlab_tool(monkeypatch) -> None:
    seen: dict[str, bool] = {}

    class _FakeImpl:
        argparse = None

        def main(self) -> int:
            seen["called"] = True
            return 0

    monkeypatch.setattr(factor_project_evaluate_factor, "_load_impl", lambda: _FakeImpl())

    assert factor_project_evaluate_factor.main() == 0
    assert seen["called"] is True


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
        run_curated_regression.format_curated_command("audit"),
        run_curated_regression.format_curated_command("perf"),
        run_curated_regression.format_curated_command("hotpath"),
    ]
    assert "tools/data_quality_audit.py" in lines[1]
    assert "tools/hotpath_smoke.py" in lines[3]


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


def test_strategy_static_check_accepts_panel_template_shape() -> None:
    source = """
def build_panel_features(panel):
    panel = panel.sort_values(["stock_code", "trade_date"]).copy()
    panel["ma5"] = panel.groupby("stock_code")["close"].transform(lambda s: s.rolling(5).mean())
    return panel

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["direction"] = ""
    df.loc[df["ma5"] > 1, "direction"] = "buy"
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert report["has_panel_features"] is True


def test_performance_budget_detects_elapsed_regression() -> None:
    payload = performance_budget.evaluate_performance_budget(
        report={"comparison_elapsed_sec": 13.0},
        baseline={"comparison_elapsed_sec": 10.0},
        budget={"max_regression_pct": 20.0},
    )

    assert payload["ok"] is False
    assert payload["violations"][0]["kind"] == "elapsed_regression_exceeded"


def test_real_backtest_acceptance_matrix_wraps_strategy_and_panel(monkeypatch, tmp_path) -> None:
    calls: list[dict[str, object]] = []

    def _fake_run_engine_matrix(**kwargs):
        calls.append(kwargs)
        return {
            "summary": {
                "case_count": 1,
                "completed_pairs": 1,
                "v2_only_completed": 0,
                "within_tolerance": 1,
                "semantic_gaps": 0,
                "v2_blockers": 0,
                "v1_control_blockers": 0,
                "engine_failures": 0,
                "incomplete_matrix": 0,
            }
        }

    monkeypatch.setattr(real_backtest_acceptance_matrix, "run_engine_matrix", _fake_run_engine_matrix)
    payload = real_backtest_acceptance_matrix.run_project_matrix(
        strategies=("strategies.demo",),
        windows=(("20240101", "20240131"),),
        engines=("v2",),
        panel_sources=("off", "parquet"),
        output_dir=tmp_path,
    )

    assert payload["summary"]["matrix_count"] == 2
    assert payload["summary"]["within_tolerance"] == 2
    assert [call["strategy"] for call in calls] == ["strategies.demo", "strategies.demo"]
    assert [matrix["panel_source"] for matrix in payload["matrices"]] == ["off", "parquet"]
