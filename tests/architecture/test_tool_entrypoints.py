from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.data_quality_audit as data_quality_audit  # noqa: E402
import tools.run_curated_regression as run_curated_regression  # noqa: E402
import tools.run_static_allocation_backtest as static_allocation_tool  # noqa: E402
import tools.validate_strategy as validate_strategy  # noqa: E402
from core.exceptions import DataSourceError

pytestmark = pytest.mark.unit


def test_static_allocation_tool_requires_local_calendar_before_quote_loading(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import config

    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    monkeypatch.delenv("TS_TOKEN", raising=False)
    cfg = SimpleNamespace(
        paths=SimpleNamespace(repo_root=tmp_path),
        panel=SimpleNamespace(path="panel.parquet"),
        tushare=SimpleNamespace(exchange="SSE", token=""),
    )
    monkeypatch.setattr(config, "get_config", lambda: cfg)
    monkeypatch.setattr(
        static_allocation_tool,
        "_load_quote_store",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("quote loading must not start without a calendar")
        ),
    )

    with pytest.raises(DataSourceError, match="trade_calendar\\.csv"):
        static_allocation_tool.run(
            SimpleNamespace(weights='{"AAA.SH": 1.0}', weight_schedule="", start="20240102", end="20240131")
        )


def test_validate_strategy_main_uses_lazy_loaded_deps(monkeypatch, tmp_path, capsys) -> None:
    fake_cfg = SimpleNamespace(strategy=SimpleNamespace(module="strategy_library.builtin.offline_smoke"))
    seen: dict[str, object] = {}

    class _FakeService:
        def load_protocol(self, path: str):
            seen["protocol_path"] = path
            return {"version": "1"}

        def run(self, *, base_cfg, module, protocol, output_root, campaign_id, candidate_id, campaign_db, promotion):
            seen["base_cfg"] = base_cfg
            seen["module"] = module
            seen["protocol"] = protocol
            seen["output_root"] = output_root
            seen["campaign_id"] = campaign_id
            seen["candidate_id"] = candidate_id
            seen["campaign_db"] = campaign_db
            seen["promotion"] = promotion
            return {
                "module": module,
                "protocol_version": "1",
                "summary": {"passed": True, "decision": "accept"},
                "output_root": str(tmp_path / "validation_out"),
            }

    monkeypatch.setattr(
        validate_strategy, "_load_validation_deps", lambda: (lambda *, reload=False: fake_cfg, _FakeService)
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
            promotion=True,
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
    assert seen["promotion"] is True
    stdout = capsys.readouterr().out
    assert "decision=accept" in stdout


def test_run_curated_regression_dry_run_prints_curated_pytest_commands(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        run_curated_regression, "parse_args", lambda: SimpleNamespace(group="integration", dry_run=True, json_out=None)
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
        run_curated_regression, "parse_args", lambda: SimpleNamespace(group="all", dry_run=False, json_out=None)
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
        run_curated_regression, "parse_args", lambda: SimpleNamespace(group="gate", dry_run=True, json_out=None)
    )

    rc = run_curated_regression.main()

    assert rc == 0
    lines = [line.strip() for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert lines == [
        run_curated_regression.format_curated_command("debt"),
        run_curated_regression.format_curated_command("llm_authoring"),
        run_curated_regression.format_curated_command("research_trust"),
        run_curated_regression.format_curated_command("audit"),
        run_curated_regression.format_curated_command("maintainability"),
        run_curated_regression.format_curated_command("perf"),
        run_curated_regression.format_curated_command("hotpath"),
    ]
    assert "tools/llm_authoring_gate.py" in lines[1]
    assert "tests/authoring/test_strategy_validation_service.py" in lines[2]
    assert "tools/data_quality_audit.py" in lines[3]
    assert "tools/audit_maintainability.py" in lines[4]
    assert "tools/hotpath_smoke.py" in lines[6]


def test_run_curated_regression_runs_audit_as_data_quality_command(monkeypatch) -> None:
    seen: list[tuple[list[str], dict[str, str] | None]] = []

    class _Completed:
        returncode = 0

    monkeypatch.setattr(
        run_curated_regression, "parse_args", lambda: SimpleNamespace(group="audit", dry_run=False, json_out=None)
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

    rc = data_quality_audit.main(["--target", "local-source", "--sample-size", "50", "--json-out", str(json_out)])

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
        ["--target", "price-frame-quality", "--input", str(tmp_path), "--json-out", str(json_out)]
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
                "schema_version": 3,
                "created_at_utc": "2026-01-01T00:00:00+00:00",
                "source": "unit",
                "source_config": {"source": "unit"},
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

    rc = data_quality_audit.main(["--target", "panel-manifest", "--input", str(manifest), "--json-out", str(json_out)])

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
                "schema_version": 3,
                "created_at_utc": "2026-01-01T00:00:00+00:00",
                "source": "unit",
                "source_config": {"source": "unit"},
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

    rc = data_quality_audit.main(["--target", "panel-manifest", "--input", str(panel), "--json-out", str(json_out)])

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

    rc = data_quality_audit.main(["--target", "point-in-time", "--input", str(data_path), "--json-out", str(json_out)])

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 1
    assert payload["ok"] is False
    assert payload["report"]["issues"][0]["code"] == "future_available_at"


@pytest.mark.parametrize("suffix", ["csv", "parquet", "xlsx", "cſv"])
@pytest.mark.parametrize("available_at, expected_code", [("2024-01-02", None), ("2024-01-04", "future_available_at")])
def test_data_quality_audit_pit_dataset_cli_checks_visibility(tmp_path, suffix, available_at, expected_code) -> None:
    data_path = tmp_path / f"industry.{suffix}"
    frame = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ"],
            "effective_from": ["2024-01-01"],
            "effective_to": ["2024-01-31"],
            "available_at": [available_at],
            "trade_date": ["2024-01-03"],
        }
    )
    writer = {"csv": frame.to_csv, "cſv": frame.to_csv, "parquet": frame.to_parquet, "xlsx": frame.to_excel}[suffix]
    writer(data_path, index=False)
    json_out = tmp_path / "pit_dataset.json"

    rc = data_quality_audit.main(
        [
            "--target",
            "pit-dataset",
            "--input",
            str(data_path),
            "--reference-trade-date-col",
            "trade_date",
            "--json-out",
            str(json_out),
        ]
    )

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == (1 if expected_code else 0)
    assert payload["ok"] is (expected_code is None)
    assert payload["target"] == "pit-dataset"
    assert payload["report"]["dataset_type"] == "pit_dataset"
    assert {issue["code"] for issue in payload["report"]["issues"]} == ({expected_code} if expected_code else set())
