from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import authoring_worker
from tools import codex_strategy

pytestmark = pytest.mark.unit


def test_worker_launch_failure_keeps_the_attempted_full_source(tmp_path, monkeypatch):
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)
    source = tmp_path / "strategy_library/generated/attempt.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"# exact attempted source\n")
    monkeypatch.setattr(authoring_worker, "_trusted_local_env", lambda output_root: {})
    monkeypatch.setattr(
        authoring_worker.subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("cannot launch"))
    )
    output = tmp_path / "run"
    assert (
        authoring_worker._run_worker(
            entrypoint="backtest",
            args=["--module", "strategy_library.generated.attempt"],
            output_root=output,
            timeout_sec=3,
        )
        == 1
    )
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "worker_launch_failed"
    assert Path(summary["source_snapshot"]["path"]).read_bytes() == source.read_bytes()


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_codex_strategy_top_level_help_lists_all_commands(flag, capsys) -> None:
    rc = codex_strategy.main([flag])

    captured = capsys.readouterr()
    assert rc == 0
    assert captured.err == ""
    for command in ("backtest", "validate", "capabilities", "fields", "scaffold", "check", "compile", "contract"):
        assert command in captured.out


def test_compile_explains_the_loaded_strategy_plan(capsys) -> None:
    rc = codex_strategy.main(["compile", "--module", "strategy_library.builtin.offline_smoke", "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["status"] == "compiled"
    assert payload["plan"]["execution_mode"] == "panel"
    assert payload["plan"]["stages"] == {
        "panel_features": True,
        "panel_signals": True,
        "single_signals": False,
        "target_weights": False,
    }
    assert "panel_features" in payload["requirements"]["execution_stages"]


@pytest.mark.parametrize("command", ["backtest", "validate"])
def test_worker_help_bypasses_module_output_and_normal_worker(command, monkeypatch, tmp_path, capsys) -> None:
    calls: list[str] = []

    def _fake_help(entrypoint: str) -> int:
        calls.append(entrypoint)
        print(f"underlying {entrypoint} help --module")
        return 0

    def _unexpected_worker(**kwargs):
        pytest.fail(f"normal worker called for help: {kwargs}")

    monkeypatch.setattr(codex_strategy, "ROOT", tmp_path)
    monkeypatch.setattr(codex_strategy, "_run_entrypoint_help", _fake_help)
    monkeypatch.setattr(authoring_worker, "_run_worker", _unexpected_worker)

    rc = codex_strategy.main([command, "--help"])

    captured = capsys.readouterr()
    assert rc == 0
    assert calls == [command]
    assert f"underlying {command} help" in captured.out
    assert "--module" in captured.out
    assert "--worker-timeout SECONDS" in captured.out
    assert "default: 3600" in captured.out
    if command == "validate":
        assert "config fallback is disabled" in captured.out
        assert "--output-root PATH" in captured.out
    else:
        assert "--output-dir PATH" in captured.out
    assert not (tmp_path / "output").exists()


def test_capabilities_supports_registry_text_and_single_json(monkeypatch, capsys) -> None:
    records = {
        "market_features": {
            "id": "market_features",
            "description": "Cross-sectional market features.",
            "profiles": ["rule", "factor"],
            "recipes": ["market_features.md"],
            "registry_version": "1",
            "runtime": {"id": "v1", "status": "available"},
        },
        "panel": {
            "id": "panel",
            "description": "Whole-market panel hooks.",
            "profiles": ["panel"],
            "recipes": ["panel.md"],
            "registry_version": "1",
            "runtime": {"id": "v1", "status": "unavailable"},
        },
    }
    calls: list[str | None] = []

    def _payload(capability_id=None, *, runtime_id=None):
        calls.append((capability_id, runtime_id))
        if capability_id is None:
            return {
                "schema_version": "1",
                "registry_version": "1",
                "runtime": {"id": runtime_id, "supported_capabilities": []},
                "profiles": ["rule", "factor", "panel"],
                "capabilities": list(records.values()),
            }
        return records[capability_id]

    api = SimpleNamespace(
        STANDARD_RUNTIME_ID="v1", list_capabilities=lambda: ("market_features", "panel"), capability_payload=_payload
    )
    monkeypatch.setattr(codex_strategy, "_authoring_api", lambda: api)

    assert codex_strategy.main(["capabilities"]) == 0
    text_output = capsys.readouterr().out
    assert "capability_count=2" in text_output
    assert "id=market_features" in text_output
    assert "runtime=v1:available" in text_output
    assert "summary=Cross-sectional market features." in text_output
    assert "recipes=" not in text_output

    assert codex_strategy.main(["capabilities", "--id", "panel", "--json"]) == 0
    json_output = json.loads(capsys.readouterr().out)
    assert json_output["id"] == "panel"
    assert json_output["profiles"] == ["panel"]
    assert calls == [(None, "v1"), ("panel", "v1")]

    assert codex_strategy.main(["capabilities", "--available-only", "--json"]) == 0
    available = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in available["capabilities"]] == ["market_features"]
    assert available["available_only"] is True


def test_capabilities_forwards_dynamic_engine_context(monkeypatch, capsys) -> None:
    calls: list[dict[str, object]] = []

    def _payload(capability_id=None, **kwargs):
        calls.append({"capability_id": capability_id, **kwargs})
        return {"id": capability_id, "runtime": {"id": "v1", "status": "available", "missing_capabilities": []}}

    monkeypatch.setattr(
        codex_strategy, "_authoring_api", lambda: SimpleNamespace(STANDARD_RUNTIME_ID="v1", capability_payload=_payload)
    )

    rc = codex_strategy.main(
        [
            "capabilities",
            "--id",
            "target_weight_decision",
            "--portfolio-engine",
            "target_weight",
            "--run-mode",
            "curve",
            "--json",
        ]
    )

    assert rc == 0
    assert json.loads(capsys.readouterr().out)["runtime"]["status"] == "available"
    from backtest.engines.contracts import resolve_execution

    assert calls == [
        {
            "capability_id": "target_weight_decision",
            "runtime_id": "v1",
            "portfolio_engine": "target_weight",
            "run_mode": "curve",
            "execution": resolve_execution("target_weight", "curve"),
        }
    ]


def test_fields_supports_alias_lookup_and_safe_configured_payload(monkeypatch, capsys) -> None:
    from strategies.authoring.fields import StrategyField

    field = StrategyField("volume", "base_input", "float", aliases=("vol",))
    api = SimpleNamespace(
        field_definition=lambda name: field if name in {"vol", "volume"} else None,
        field_catalog_payload=lambda: {
            "catalog_version": "1",
            "base_input_fields": ["trade_date", "stock_code", "volume"],
            "reserved_fields": ["trade_date", "stock_code", "volume", "direction"],
            "fields": [field.to_dict()],
        },
        standard_runtime_payload=lambda: {"id": "v1", "supported_capabilities": ["cross_section"]},
    )
    cfg = SimpleNamespace(panel=SimpleNamespace(source="parquet", daily_fields=("amount", "net_mf_amount")))

    import config

    monkeypatch.setattr(config, "get_config", lambda: cfg)
    monkeypatch.setattr(codex_strategy, "_authoring_api", lambda: api)

    assert codex_strategy.main(["fields", "--id", "vol", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == "volume"

    assert codex_strategy.main(["fields", "--configured", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    configured = payload["configured_environment"]
    assert configured == {
        "claim": "configured_not_guaranteed_present",
        "configured_input_fields": ["trade_date", "stock_code", "volume", "amount", "net_mf_amount"],
        "panel_daily_fields": ["amount", "net_mf_amount"],
        "panel_source": "parquet",
        "runtime": {"id": "v1", "supported_capabilities": ["cross_section"]},
    }
    assert "password" not in repr(payload).casefold()


def test_scaffold_passes_profile_capabilities_and_no_overwrite(monkeypatch, tmp_path, capsys) -> None:
    captured: dict[str, object] = {}
    output_path = tmp_path / "strategy_library" / "generated" / "demo_factor.py"

    def _scaffold_strategy(**kwargs):
        captured.update(kwargs)
        return {
            "status": "created",
            "path": str(output_path),
            "module": "strategy_library.generated.demo_factor",
            "manifest": {"profile": "factor", "capabilities": ["market_features", "risk_controls"]},
        }

    api = SimpleNamespace(STANDARD_RUNTIME_ID="v1", scaffold_strategy=_scaffold_strategy)
    monkeypatch.setattr(codex_strategy, "_authoring_api", lambda: api)

    rc = codex_strategy.main(
        [
            "scaffold",
            "--name",
            "demo_factor",
            "--profile",
            "factor",
            "--capability",
            "market_features",
            "--capability",
            "risk_controls",
            "--output",
            str(output_path),
        ]
    )

    output = capsys.readouterr().out
    assert rc == 0
    assert captured == {
        "name": "demo_factor",
        "profile": "factor",
        "capabilities": ("market_features", "risk_controls"),
        "excluded_capabilities": (),
        "output_path": output_path,
        "force": False,
        "runtime_id": "v1",
        "allow_unavailable_runtime": False,
    }
    assert f"path={output_path}" in output
    assert "profile=factor" in output
    assert "resolved_capabilities=market_features, risk_controls" in output


def test_scaffold_passes_optional_capability_exclusions(monkeypatch, capsys) -> None:
    captured: dict[str, object] = {}

    def _scaffold_strategy(**kwargs):
        captured.update(kwargs)
        return {
            "status": "created",
            "path": "D:/repo/strategy_library/generated/demo_panel.py",
            "module": "strategy_library.generated.demo_panel",
            "manifest": {
                "profile": "panel",
                "capabilities": ["panel_features", "research_contract", "time_series_rules"],
                "excluded_capabilities": ["panel_signals"],
            },
        }

    monkeypatch.setattr(
        codex_strategy,
        "_authoring_api",
        lambda: SimpleNamespace(STANDARD_RUNTIME_ID="v1", scaffold_strategy=_scaffold_strategy),
    )

    rc = codex_strategy.main(
        ["scaffold", "--name", "demo_panel", "--profile", "panel", "--without-capability", "panel_signals"]
    )

    assert rc == 0
    assert captured["excluded_capabilities"] == ("panel_signals",)
    assert captured["runtime_id"] == "v1"
    assert "excluded_capabilities=panel_signals" in capsys.readouterr().out


def test_scaffold_forwards_dynamic_engine_context(monkeypatch, capsys) -> None:
    captured: dict[str, object] = {}

    def _scaffold_strategy(**kwargs):
        captured.update(kwargs)
        return {
            "status": "created",
            "path": "D:/repo/strategy_library/generated/dynamic.py",
            "module": "strategy_library.generated.dynamic",
            "manifest": {
                "profile": "panel",
                "capabilities": ["target_weight_decision"],
                "runtime_unavailable_capabilities": {},
            },
        }

    monkeypatch.setattr(
        codex_strategy,
        "_authoring_api",
        lambda: SimpleNamespace(STANDARD_RUNTIME_ID="v1", scaffold_strategy=_scaffold_strategy),
    )

    rc = codex_strategy.main(
        [
            "scaffold",
            "--name",
            "dynamic",
            "--profile",
            "panel",
            "--capability",
            "target_weight_decision",
            "--portfolio-engine",
            "target_weight",
            "--run-mode",
            "curve",
        ]
    )

    assert rc == 0
    assert captured["portfolio_engine"] == "target_weight"
    assert captured["run_mode"] == "curve"
    assert "resolved_capabilities=target_weight_decision" in capsys.readouterr().out


def test_scaffold_json_reports_resolved_manifest(monkeypatch, capsys) -> None:
    result = {
        "status": "created",
        "path": "D:/repo/strategy_library/generated/demo_panel.py",
        "module": "strategy_library.generated.demo_panel",
        "manifest": {"profile": "panel", "capabilities": ["panel"]},
    }
    api = SimpleNamespace(STANDARD_RUNTIME_ID="v1", scaffold_strategy=lambda **kwargs: result)
    monkeypatch.setattr(codex_strategy, "_authoring_api", lambda: api)

    rc = codex_strategy.main(
        ["scaffold", "--name", "demo_panel", "--profile", "panel", "--capability", "panel", "--json"]
    )

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["path"].endswith("demo_panel.py")
    assert payload["manifest"]["capabilities"] == ["panel"]
    assert payload["resolved_capabilities"] == ["panel"]


def test_scaffold_passes_explicit_runtime_availability_opt_in(monkeypatch, capsys) -> None:
    captured: dict[str, object] = {}

    def _scaffold_strategy(**kwargs):
        captured.update(kwargs)
        return {
            "status": "created",
            "path": "D:/repo/strategy_library/generated/demo_schema.py",
            "module": "strategy_library.generated.demo_schema",
            "manifest": {
                "profile": "rule",
                "runtime_id": "v1",
                "runtime_unavailable_capabilities": {"portfolio_construction": ["portfolio_construction"]},
                "capabilities": ["portfolio_construction", "time_series_rules"],
            },
        }

    monkeypatch.setattr(
        codex_strategy,
        "_authoring_api",
        lambda: SimpleNamespace(STANDARD_RUNTIME_ID="v1", scaffold_strategy=_scaffold_strategy),
    )

    rc = codex_strategy.main(
        [
            "scaffold",
            "--name",
            "demo_schema",
            "--capability",
            "portfolio_construction",
            "--runtime",
            "v1",
            "--allow-unavailable-runtime",
        ]
    )

    assert rc == 0
    assert captured["runtime_id"] == "v1"
    assert captured["allow_unavailable_runtime"] is True
    assert "runtime_unavailable_capabilities=" in capsys.readouterr().out


def test_check_defaults_to_draft_and_supports_explicit_promotion(monkeypatch, tmp_path, capsys) -> None:
    source = tmp_path / "strategy_library" / "generated" / "demo.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def build_panel_features(panel):\n    return panel.copy()\n\n"
        "def build_panel_signals(panel):\n    return panel.copy()\n",
        encoding="utf-8",
    )
    captured: dict[str, object] = {}

    def _fake_check(paths, *, strict_authoring=False, **kwargs):
        captured["paths"] = tuple(paths)
        captured["strict_authoring"] = strict_authoring
        return {"ok": True, "strategy_count": 1, "reports": [{"ok": True, "path": str(source), "issues": []}]}

    import strategies.static_check as static_check

    monkeypatch.setattr(codex_strategy, "ROOT", tmp_path)
    monkeypatch.setattr(static_check, "check_strategy_files", _fake_check)

    rc = codex_strategy.main(["check", "--module", "strategy_library.generated.demo", "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["ok"] is True
    assert payload["profile"] == "draft"
    assert payload["security"]["status"] == "pass"
    assert captured == {"paths": (source.resolve(),), "strict_authoring": False}

    rc = codex_strategy.main(
        ["check", "--module", "strategy_library.generated.demo", "--profile", "promotion", "--json"]
    )

    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["profile"] == "promotion"
    assert captured == {"paths": (source.resolve(),), "strict_authoring": True}


def test_check_combines_strict_authoring_with_source_security(monkeypatch, tmp_path) -> None:
    source = tmp_path / "unsafe.py"
    source.write_text("import pathlib\n", encoding="utf-8")

    import strategies.static_check as static_check

    monkeypatch.setattr(
        static_check,
        "check_strategy_files",
        lambda paths, strict_authoring=False: {
            "ok": True,
            "strategy_count": 1,
            "reports": [{"ok": True, "path": str(source), "issues": []}],
        },
    )

    payload = codex_strategy._profiled_authoring_check(source, profile="promotion")

    assert payload["ok"] is False
    assert payload["security"]["status"] == "fail"
    assert any(issue["code"] == "strategy_security_failed" for issue in payload["blocking_issues"])


def test_check_returns_failure_and_rejects_outside_source(monkeypatch, tmp_path, capsys) -> None:
    source = tmp_path / "strategy_library" / "generated" / "bad.py"
    source.parent.mkdir(parents=True)
    source.write_text("__REQUIRED__ = True\n", encoding="utf-8")
    monkeypatch.setattr(codex_strategy, "ROOT", tmp_path)
    monkeypatch.setattr(
        codex_strategy,
        "_profiled_authoring_check",
        lambda path, profile="draft": {
            "ok": False,
            "profile": profile,
            "diagnostics_ok": False,
            "promotion_ready": False,
            "strategy_count": 1,
            "reports": [
                {
                    "ok": False,
                    "path": str(path),
                    "issues": [
                        {
                            "severity": "error",
                            "code": "unresolved_required_placeholder",
                            "message": "replace __REQUIRED__",
                        }
                    ],
                }
            ],
        },
    )

    rc = codex_strategy.main(["check", "--path", str(source), "--profile", "promotion"])

    output = capsys.readouterr().out
    assert rc == 1
    assert "ok=false" in output
    assert "unresolved_required_placeholder" in output

    outside = tmp_path.parent / "outside_strategy.py"
    with pytest.raises(SystemExit) as exc_info:
        codex_strategy.main(["check", "--path", str(outside)])
    assert exc_info.value.code == 2


def test_script_entrypoint_reports_worker_parameter_errors_without_traceback(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)

    rc = codex_strategy._script_main(
        ["backtest", "--module", "strategy_library.generated.demo", "--output-dir", str(tmp_path / "outside")]
    )

    captured = capsys.readouterr()
    assert rc == 2
    assert "output must be inside" in captured.err
    assert "Traceback" not in captured.err

    rc = codex_strategy._script_main(["backtest", "--module", "strategy_library.generated.demo", "--worker-timeout"])
    captured = capsys.readouterr()
    assert rc == 2
    assert "--worker-timeout requires a value" in captured.err
    assert "Traceback" not in captured.err

    rc = codex_strategy._script_main(
        [
            "backtest",
            "--module",
            "strategy_library.generated.demo",
            "--output-dir",
            str(tmp_path / "output" / "demo"),
            "--worker-timeout",
            "not-an-integer",
        ]
    )
    captured = capsys.readouterr()
    assert rc == 2
    assert "--worker-timeout must be an integer" in captured.err
    assert "Traceback" not in captured.err


def test_codex_strategy_preserves_trusted_environment_and_arguments(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("SAFE_SETTING", "visible")
    monkeypatch.setenv("BROKER_API_TOKEN", "available")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "untrusted_imports"))
    monkeypatch.setattr(
        authoring_worker, "_trusted_git_identity", lambda: {"commit": "a" * 40, "branch": "main", "dirty": False}
    )
    env = authoring_worker._trusted_local_env(tmp_path)

    assert env["SAFE_SETTING"] == "visible"
    assert env["BROKER_API_TOKEN"] == "available"
    assert "PYTHONPATH" not in env
    assert env["RUN_META_GIT"] == "0"
    assert json.loads(env["CODEX_GIT_IDENTITY_JSON"])["commit"] == "a" * 40

    captured: dict[str, object] = {}

    def _fake_run_worker(*, entrypoint, args, output_root, timeout_sec):
        captured.update(
            {"entrypoint": entrypoint, "args": list(args), "output_root": output_root, "timeout_sec": timeout_sec}
        )
        return 0

    monkeypatch.setattr(authoring_worker, "_run_worker", _fake_run_worker)
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)
    output_root = tmp_path / "output" / "run"

    rc = codex_strategy.main(
        [
            "backtest",
            "--module",
            "strategy_library.generated.demo",
            "--start-time",
            "20250102",
            "--end-time",
            "20250131",
            "--skip-static-check",
            "--output-dir",
            str(output_root),
            "--json-out",
            "summary-copy.json",
            "--worker-timeout",
            "12",
        ]
    )

    args = captured["args"]
    assert rc == 0
    assert captured["entrypoint"] == "backtest"
    assert captured["timeout_sec"] == 12
    assert captured["output_root"] == output_root.resolve()
    assert args.count("--json-out") == 1
    assert Path(args[args.index("--json-out") + 1]) == output_root / "summary-copy.json"
    assert "--skip-static-check" in args


def test_codex_strategy_forwards_target_weight_curve_flag(monkeypatch, tmp_path) -> None:
    captured: dict[str, object] = {}

    def fake_run_worker(*, entrypoint, args, output_root, timeout_sec):
        captured.update(
            {"entrypoint": entrypoint, "args": list(args), "output_root": output_root, "timeout_sec": timeout_sec}
        )
        return 0

    monkeypatch.setattr(authoring_worker, "_run_worker", fake_run_worker)
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)
    output_root = tmp_path / "output" / "dynamic"

    rc = codex_strategy.main(
        [
            "backtest",
            "--module",
            "strategy_library.generated.dynamic_fixture",
            "--start-time",
            "20250102",
            "--end-time",
            "20250331",
            "--target-weight-curve",
            "--override",
            "portfolio.max_single_position_pct=0.3",
            "--output-dir",
            str(output_root),
        ]
    )

    assert rc == 0
    assert captured["entrypoint"] == "backtest"
    assert "--target-weight-curve" in captured["args"]
    assert captured["args"].count("--override") == 1


def test_codex_strategy_forwards_target_weight_assess_flag(monkeypatch, tmp_path) -> None:
    captured: dict[str, object] = {}

    def fake_run_worker(*, entrypoint, args, output_root, timeout_sec):
        captured.update(
            {"entrypoint": entrypoint, "args": list(args), "output_root": output_root, "timeout_sec": timeout_sec}
        )
        return 0

    monkeypatch.setattr(authoring_worker, "_run_worker", fake_run_worker)
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)
    output_root = tmp_path / "output" / "dynamic-assess"

    rc = codex_strategy.main(
        [
            "backtest",
            "--module",
            "strategy_library.generated.dynamic_fixture",
            "--start-time",
            "20250102",
            "--end-time",
            "20250331",
            "--target-weight-assess",
            "--output-dir",
            str(output_root),
        ]
    )

    assert rc == 0
    assert captured["entrypoint"] == "backtest"
    assert "--target-weight-assess" in captured["args"]


def test_codex_strategy_rejects_broad_output_roots_and_ambiguous_options(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)

    with pytest.raises(ValueError, match="output must be inside"):
        codex_strategy.main(
            ["backtest", "--module", "strategy_library.generated.demo", "--output-dir", str(tmp_path / "outside")]
        )

    output_root = tmp_path / "output" / "run"
    with pytest.raises(ValueError, match="--json-out must be inside"):
        codex_strategy.main(
            [
                "backtest",
                "--module",
                "strategy_library.generated.demo",
                "--output-dir",
                str(output_root),
                "--json-out",
                str(tmp_path / "outside.json"),
            ]
        )
    with pytest.raises(ValueError, match="duplicate options"):
        codex_strategy.main(
            [
                "backtest",
                "--module",
                "strategy_library.generated.first",
                "--module",
                "strategy_library.generated.second",
            ]
        )
    with pytest.raises(ValueError, match="approved strategy namespaces"):
        codex_strategy.main(["validate", "--module", str(tmp_path / "outside.py")])


def test_codex_strategy_limits_campaign_database_location(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)
    allowed_db = tmp_path / "output" / "codex_campaigns" / "research.sqlite3"

    paths = authoring_worker._campaign_db_write_paths(["--campaign-id", "campaign-a", "--campaign-db", str(allowed_db)])

    assert paths[0] == allowed_db.resolve()
    assert {path.name for path in paths[1:]} == {
        "research.sqlite3-journal",
        "research.sqlite3-shm",
        "research.sqlite3-wal",
    }
    with pytest.raises(ValueError, match="campaign DB must be inside"):
        authoring_worker._campaign_db_write_paths(
            ["--campaign-id", "campaign-a", "--campaign-db", str(tmp_path / "outside.sqlite3")]
        )
    with pytest.raises(ValueError, match="campaign DB must be inside"):
        authoring_worker._campaign_db_write_paths(["--campaign-db", str(tmp_path / "outside-with-protocol-id.sqlite3")])


def test_codex_strategy_returns_stable_timeout_code(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)
    monkeypatch.setattr(authoring_worker, "_trusted_git_identity", lambda: {})
    output_root = tmp_path / "output" / "run"
    output_root.mkdir(parents=True)
    for name in ("summary.json", "static_check.json", "execution_stages.json"):
        (output_root / name).write_text(json.dumps({"status": "stale", "name": name}), encoding="utf-8")

    def _timeout(*args, **kwargs):
        assert args[0][1:4] == ["-I", "-X", "utf8"]
        assert Path(args[0][4]) == authoring_worker.BACKTEST_WORKER_PATH
        assert authoring_worker.BACKTEST_WORKER_PATH.is_file()
        assert kwargs["encoding"] == "utf-8"
        raise subprocess.TimeoutExpired(args[0], timeout=3, output="partial\n", stderr="stalled\n")

    monkeypatch.setattr(authoring_worker.subprocess, "run", _timeout)

    rc = authoring_worker._run_worker(
        entrypoint="backtest",
        args=["--module", "strategy_library.generated.demo"],
        output_root=output_root,
        timeout_sec=3,
    )

    captured = capsys.readouterr()
    assert rc == 124
    assert "partial" in captured.out
    assert "stalled" in captured.err
    assert "timed out after 3 seconds" in captured.err
    summary = json.loads((tmp_path / "output" / "run" / "summary.json").read_text(encoding="utf-8"))
    static_check = json.loads((tmp_path / "output" / "run" / "static_check.json").read_text(encoding="utf-8"))
    execution_stages = json.loads((tmp_path / "output" / "run" / "execution_stages.json").read_text(encoding="utf-8"))
    assert summary["status"] == "worker_timeout"
    assert summary["failure_stage"] == "worker_process"
    assert summary["timed_out"] is True
    assert static_check["status"] == "not_completed"
    assert execution_stages["worker_process"]["failure_code"] == "worker_timeout"
    assert execution_stages["worker_process"]["timed_out"] is True


def test_worker_synthesizes_artifacts_for_launch_and_missing_output(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)
    monkeypatch.setattr(authoring_worker, "_trusted_git_identity", lambda: {})
    launch_root = tmp_path / "output" / "launch"
    launch_root.mkdir(parents=True)
    for name in ("summary.json", "static_check.json", "execution_stages.json"):
        (launch_root / name).write_text(json.dumps({"status": "stale", "name": name}), encoding="utf-8")

    monkeypatch.setattr(
        authoring_worker.subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("cannot start"))
    )
    assert (
        authoring_worker._run_worker(
            entrypoint="backtest",
            args=["--module", "strategy_library.generated.demo"],
            output_root=launch_root,
            timeout_sec=3,
        )
        == 1
    )
    launch_summary = json.loads((launch_root / "summary.json").read_text(encoding="utf-8"))
    launch_static = json.loads((launch_root / "static_check.json").read_text(encoding="utf-8"))
    launch_stages = json.loads((launch_root / "execution_stages.json").read_text(encoding="utf-8"))
    assert launch_summary["status"] == "worker_launch_failed"
    assert launch_static["status"] == "not_completed"
    assert launch_stages["worker_process"]["failure_code"] == "worker_launch_failed"

    missing_root = tmp_path / "output" / "missing"
    monkeypatch.setattr(
        authoring_worker.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, "", "")
    )
    assert (
        authoring_worker._run_worker(
            entrypoint="backtest",
            args=["--module", "strategy_library.generated.demo"],
            output_root=missing_root,
            timeout_sec=3,
        )
        == 1
    )
    missing_summary = json.loads((missing_root / "summary.json").read_text(encoding="utf-8"))
    assert missing_summary["status"] == "worker_artifact_missing"


@pytest.mark.parametrize(
    ("return_code", "expected_status", "expected_return_code"),
    [(0, "worker_artifact_missing", 1), (7, "worker_process_failed", 7)],
)
def test_worker_replaces_stale_artifacts_after_early_exit(
    monkeypatch, tmp_path, return_code, expected_status, expected_return_code
) -> None:
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)
    monkeypatch.setattr(authoring_worker, "_trusted_git_identity", lambda: {})
    output_root = tmp_path / "output" / f"stale-{return_code}"
    output_root.mkdir(parents=True)
    for name in ("summary.json", "static_check.json", "execution_stages.json"):
        (output_root / name).write_text(json.dumps({"status": "stale", "name": name}), encoding="utf-8")
    monkeypatch.setattr(
        authoring_worker.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], return_code, "", ""),
    )

    actual_return_code = authoring_worker._run_worker(
        entrypoint="backtest",
        args=["--module", "strategy_library.generated.demo"],
        output_root=output_root,
        timeout_sec=3,
    )

    summary = json.loads((output_root / "summary.json").read_text(encoding="utf-8"))
    static_check = json.loads((output_root / "static_check.json").read_text(encoding="utf-8"))
    stages = json.loads((output_root / "execution_stages.json").read_text(encoding="utf-8"))
    assert actual_return_code == expected_return_code
    assert summary["status"] == expected_status
    assert static_check["status"] == "not_completed"
    assert stages["worker_process"]["failure_code"] == expected_status


def test_worker_preserves_child_failure_artifact(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(authoring_worker, "ROOT", tmp_path)
    monkeypatch.setattr(authoring_worker, "_trusted_git_identity", lambda: {})
    output_root = tmp_path / "output" / "child"
    output_root.mkdir(parents=True)
    expected = {"ok": False, "status": "loader_failed", "reason": "bad Strategy"}

    def _child_failure(*args, **kwargs):
        (output_root / "summary.json").write_text(json.dumps(expected), encoding="utf-8")
        return subprocess.CompletedProcess(args[0], 1, "", "")

    monkeypatch.setattr(authoring_worker.subprocess, "run", _child_failure)

    assert (
        authoring_worker._run_worker(
            entrypoint="backtest",
            args=["--module", "strategy_library.generated.demo"],
            output_root=output_root,
            timeout_sec=3,
        )
        == 1
    )
    assert json.loads((output_root / "summary.json").read_text(encoding="utf-8")) == expected
