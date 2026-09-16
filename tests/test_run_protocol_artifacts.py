from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import run_protocol_artifacts as run_protocol_artifacts_module
from app.run_protocol_artifacts import build_compiled_plan, build_research_audit
from app.session_metadata import write_completed_metadata
from backtest.artifacts import (
    ArtifactGenerationError,
    ArtifactSource,
    current_pointer_path,
    has_pending_generation,
    resolve_current_generation,
    stage_artifact_generation,
)
from strategies.spec import StrategySpec
from core.universe import UniverseResolution, UniverseSpec
from tests_support.run_protocol_artifacts import (
    build_risk_control_spec,
    build_run_protocol_context,
    build_strategy_spec,
)
from tools.inspect_run_artifacts import (
    inspect_artifact_generation,
    inspect_run_artifacts,
    resolve_run_meta_path,
)


pytestmark = pytest.mark.unit


def test_resolve_run_meta_path_defaults_to_pipeline_root(tmp_path: Path, monkeypatch) -> None:
    run_meta_dir = tmp_path / "output" / "pipeline" / "run_meta"
    run_meta_dir.mkdir(parents=True)
    metadata_path = run_meta_dir / "run-001.json"
    metadata_path.write_text("{}", encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    assert resolve_run_meta_path() == Path("output") / "pipeline" / "run_meta" / "run-001.json"


def test_dynamic_artifact_manifest_includes_distinct_target_and_actual_position_paths(tmp_path: Path) -> None:
    from app.run_protocol.artifact_manifest import write_artifact_manifest

    ctx = build_run_protocol_context(tmp_path)
    ctx.cfg = replace(ctx.cfg, portfolio=replace(ctx.cfg.portfolio, engine="target_weight"))
    manifest_path = Path(ctx.run_meta_dir) / "dynamic_artifact_manifest.json"

    write_artifact_manifest(ctx, paths={"artifact_manifest": manifest_path})

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = {item["name"]: item for item in manifest["artifacts"]}
    expected = {
        "target_weight_program": "target_weight_program.json",
        "target_weight_targets": "portfolio_targets.csv",
        "target_weight_intents": "portfolio_intents.csv",
        "target_weight_positions": "portfolio_positions.csv",
    }
    for name, filename in expected.items():
        assert Path(entries[name]["path"]).name == filename
        assert entries[name]["required"] is True
    assert entries["target_weight_targets"]["path"] != entries["target_weight_positions"]["path"]
    assert set(expected) <= set(manifest["required_artifacts"])


def test_build_compiled_plan_freezes_strategy_universe_and_hashes(tmp_path: Path) -> None:
    ctx = build_run_protocol_context(tmp_path)
    ctx.universe_resolution = UniverseResolution(
        spec=UniverseSpec(
            kind="runtime_symbols",
            source="runtime.stock_code_list",
            prefixes=("300",),
            exclude_bj=True,
            exclude_st=True,
            symbols=("300001.SZ", "300002.SZ"),
        ),
        stock_code_list=("300001.SZ", "300002.SZ"),
        source="runtime.stock_code_list",
    )
    meta = {
        "config": {
            "panel": {"source": "parquet"},
            "portfolio": {"engine": "legacy"},
            "transaction_cost": {"enable": False},
            "trade_constraints": {"require_next_bar": True},
        },
        "strategy_meta": build_strategy_spec().to_dict(),
        "risk_control": build_risk_control_spec().to_dict(),
        "execution_policy": ctx.execution_policy.to_dict(),
    }

    plan = build_compiled_plan(ctx, meta)

    assert plan["artifact_type"] == "compiled_plan"
    assert plan["strategy_module"] == ctx.cfg.strategy.module
    assert plan["universe"]["source"] == "runtime.stock_code_list"
    assert plan["universe"]["prefixes"] == ["300"]
    assert plan["universe"]["stock_count"] == 2
    assert plan["universe"]["stock_code_list"] == ["300001.SZ", "300002.SZ"]
    assert plan["window"]["start_time"] == ctx.cfg.backtest.start_time
    assert plan["strategy_source"]["exists"] is True
    assert len(plan["strategy_source_hash"]) == 64
    assert len(plan["data"]["panel_identity"]["identity_hash"]) == 64
    assert len(plan["strategy_spec_hash"]) == 64
    assert len(plan["compiled_plan_hash"]) == 64


def test_build_compiled_plan_requires_resolved_universe(tmp_path: Path) -> None:
    ctx = build_run_protocol_context(tmp_path)
    ctx.universe_resolution = None
    meta = {
        "config": {"panel": {"source": "parquet"}},
        "strategy_meta": build_strategy_spec().to_dict(),
        "risk_control": build_risk_control_spec().to_dict(),
        "execution_policy": ctx.execution_policy.to_dict(),
    }

    with pytest.raises(RuntimeError, match="resolved universe"):
        build_compiled_plan(ctx, meta)


def test_build_research_audit_combines_static_and_runtime_warnings(tmp_path: Path) -> None:
    strategy_path = tmp_path / "strategy.py"
    strategy_path.write_text(
        "\n".join(
            [
                "STRATEGY_META = {'execution_mode': 'panel', 'sort_spec': ['score'], 'portfolio_num_j': 1, 'portfolio_num_i': 1}",
                "def build_panel_features(panel):",
                "    return panel.copy()",
                "def build_panel_signals(panel):",
                "    panel['future'] = panel['close'].shift(-1)",
                "    return panel",
            ]
        ),
        encoding="utf-8",
    )
    ctx = build_run_protocol_context(tmp_path, strategy_file=strategy_path)
    meta = {"git": {"dirty": True}}

    audit = build_research_audit(ctx, meta, result=None)

    codes = {issue["code"] for issue in audit["issues"]}
    assert audit["status"] == "fail"
    assert "future_data_shift" in codes
    assert "git_worktree_dirty" in codes
    assert "transaction_cost_disabled" in codes
    assert audit["sections"]["static"]["status"] == "fail"
    assert audit["sections"]["pre_run"]["status"] == "warn"
    assert audit["sections"]["post_run"]["status"] == "warn"
    phases = {issue["phase"] for issue in audit["issues"]}
    assert {"static", "pre_run", "post_run"}.issubset(phases)
    assert {item["name"] for item in audit["section_summary"]} == {"static", "pre_run", "post_run"}


def test_build_research_audit_includes_strategy_contract_warnings(tmp_path: Path) -> None:
    ctx = build_run_protocol_context(tmp_path)
    meta = {"data_manifest": {"source": "unit"}}

    audit = build_research_audit(ctx, meta, result=None)

    assert audit["strategy_contract_check"]["status"] == "warn"
    assert any(
        issue["code"] == "missing_hypothesis"
        and issue["phase"] == "pre_run"
        and issue["source"] == "strategy_contract"
        for issue in audit["issues"]
    )


def test_build_research_audit_warns_on_universe_assumption_mismatch(tmp_path: Path) -> None:
    ctx = build_run_protocol_context(tmp_path)
    ctx.strategy_spec = StrategySpec(
        top_n=2,
        sort_spec=(("score", False),),
        price_columns=("open", "close"),
        use_index_timing=False,
        use_board_timing=False,
        board_index_codes=(),
        require_board_member=False,
        portfolio_num_j=2,
        portfolio_num_i=1,
        universe_assumption={
            "prefixes": ["688"],
            "filters": {"exclude_st": True},
        },
    )
    ctx.universe_resolution = UniverseResolution(
        spec=UniverseSpec(
            kind="config_filters",
            source="config.backtest",
            prefixes=("300",),
            exclude_st=False,
        ),
        stock_code_list=("300001.SZ",),
        source="config.backtest",
    )

    audit = build_research_audit(ctx, {"data_manifest": {"source": "unit"}}, result=None)
    codes = {issue["code"] for issue in audit["issues"] if issue.get("source") == "strategy_universe"}

    assert "universe_prefixes_mismatch" in codes
    assert "universe_filter_exclude_st_mismatch" in codes
    assert audit["strategy_universe_check"]["status"] == "warn"


def test_completed_protocol_artifact_write_order_is_stable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = build_run_protocol_context(tmp_path)
    events: list[str] = []
    compiled_plan = {"compiled_plan_hash": "plan-hash"}
    audit_report = {
        "status": "warn",
        "issue_count": 1,
        "warning_count": 1,
        "error_count": 0,
        "section_summary": [],
    }
    robustness_report = {
        "status": "not_run",
        "multi_start_enabled": False,
        "multi_start": None,
    }

    def _build_compiled_plan(ctx, meta):
        events.append("build_compiled_plan")
        return compiled_plan

    def _build_research_audit(ctx, meta, result):
        events.append("build_research_audit")
        return audit_report

    def _build_robustness_report(ctx, result):
        events.append("build_robustness_report")
        return robustness_report

    def _write_json(path, payload):
        events.append(f"write:{path.name}")
        return path

    def _record_run_experiment(ctx, result, audit, **kwargs):
        events.append("record_run_experiment")
        assert audit is audit_report
        assert kwargs == {
            "compiled_plan": compiled_plan,
            "robustness_report": robustness_report,
        }
        return None

    monkeypatch.setattr(
        run_protocol_artifacts_module,
        "build_compiled_plan",
        _build_compiled_plan,
    )
    monkeypatch.setattr(
        run_protocol_artifacts_module,
        "build_research_audit",
        _build_research_audit,
    )
    monkeypatch.setattr(
        run_protocol_artifacts_module,
        "build_robustness_report",
        _build_robustness_report,
    )
    monkeypatch.setattr(run_protocol_artifacts_module, "_write_json", _write_json)
    monkeypatch.setattr(
        run_protocol_artifacts_module,
        "record_run_experiment",
        _record_run_experiment,
    )

    paths = run_protocol_artifacts_module.write_completed_run_protocol_artifacts(
        ctx,
        meta={},
        result=None,
    )

    assert events == [
        "build_compiled_plan",
        "build_research_audit",
        "build_robustness_report",
        "write:run_protocol_test_compiled_plan.json",
        "write:run_protocol_test_audit_research.json",
        "write:run_protocol_test_robustness.json",
        "record_run_experiment",
    ]
    assert list(paths) == [
        "compiled_plan",
        "audit_research",
        "robustness",
        "artifact_manifest",
    ]


def test_write_completed_metadata_writes_protocol_artifacts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = build_run_protocol_context(tmp_path)
    ctx.diagnostic_report = {
        "multi_start": {"robust_score": 0.2, "window_count": 2},
        "issues": [],
    }
    result = SimpleNamespace(
        final_net_value=1.23,
        max_drawdown=0.1,
        signal_stock_count=5,
        actual_segment_trade_count=12,
        duration_sec=2.5,
        stage_timings_or_empty=lambda: {"stage": 0.1},
    )
    monkeypatch.setattr(
        "app.run_protocol_artifacts.record_run_experiment",
        lambda ctx, result, audit_report, **kwargs: {
            "ok": True,
            "experiments_jsonl": str(ctx.output_root / "experiments" / "experiments.jsonl"),
            "best_candidates_json": str(ctx.output_root / "experiments" / "best_candidates.json"),
        },
    )

    meta = write_completed_metadata(
        ctx,
        result=result,
        strategy_meta=ctx.strategy_spec,
        risk_cfg=ctx.risk_cfg,
    )

    artifacts = meta["artifacts"]
    for key in ("compiled_plan_path", "audit_research_path", "robustness_path", "artifact_manifest_path"):
        assert Path(artifacts[key]).exists()
    run_meta_path = ctx.run_meta_dir / f"{ctx.run_id}.json"
    assert run_meta_path.exists()
    run_meta = json.loads(run_meta_path.read_text(encoding="utf-8"))
    assert run_meta["audit"]["status"] in {"pass", "warn"}
    assert set(run_meta["audit"]["sections"]) == {"static", "pre_run", "post_run"}
    assert run_meta["robustness"]["status"] == "pass"
    manifest = json.loads(Path(artifacts["artifact_manifest_path"]).read_text(encoding="utf-8"))
    names = {item["name"] for item in manifest["artifacts"]}
    assert "compiled_plan" in names
    assert "audit_research" in names
    assert "robustness" in names
    assert manifest["required_artifacts"] == ["audit_research", "compiled_plan", "robustness", "run_metadata"]
    assert manifest["summary"]["missing_required"] == []

    inspection = inspect_run_artifacts(run_meta_path)
    assert inspection["ok"] is True
    assert inspection["summary"]["fail"] == 0
    check_names = {item["name"] for item in inspection["checks"]}
    assert "compiled_plan_hash" in check_names
    assert "artifact_manifest.compiled_plan.sha256" in check_names
    assert "audit_research.sections.static" in check_names
    assert "audit_research.sections.pre_run" in check_names
    assert "audit_research.sections.post_run" in check_names


def test_inspect_run_artifacts_detects_compiled_plan_hash_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = build_run_protocol_context(tmp_path)
    result = SimpleNamespace(
        final_net_value=1.23,
        max_drawdown=0.1,
        signal_stock_count=5,
        actual_segment_trade_count=12,
        duration_sec=2.5,
        stage_timings_or_empty=lambda: {},
    )
    monkeypatch.setattr(
        "app.run_protocol_artifacts.record_run_experiment",
        lambda ctx, result, audit_report, **kwargs: None,
    )
    meta = write_completed_metadata(
        ctx,
        result=result,
        strategy_meta=ctx.strategy_spec,
        risk_cfg=ctx.risk_cfg,
    )
    compiled_plan_path = Path(meta["artifacts"]["compiled_plan_path"])
    plan = json.loads(compiled_plan_path.read_text(encoding="utf-8"))
    plan["strategy_module"] = "tampered.strategy"
    compiled_plan_path.write_text(json.dumps(plan, ensure_ascii=True, indent=2), encoding="utf-8")

    inspection = inspect_run_artifacts(ctx.run_meta_dir / f"{ctx.run_id}.json")

    assert inspection["ok"] is False
    assert any(item["name"] == "compiled_plan_hash" and item["status"] == "fail" for item in inspection["checks"])


def test_completed_metadata_atomically_publishes_pending_run_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = build_run_protocol_context(tmp_path)
    core_path = ctx.cfg.paths.signal_data / "merged_signals.csv"
    core_path.parent.mkdir(parents=True, exist_ok=True)
    core_path.write_text("trade_date,stock_code\n2024-01-02,300001.SZ\n", encoding="utf-8")
    stage_artifact_generation(
        ctx.output_root,
        ctx.run_id,
        (
            ArtifactSource(
                path=core_path,
                relative_path="signal_data/merged_signals.csv",
                catalog_key="decision_artifacts",
            ),
        ),
    )
    monkeypatch.setattr("app.run_protocol_artifacts.record_run_experiment", lambda *args, **kwargs: None)

    meta = write_completed_metadata(
        ctx,
        result=None,
        strategy_meta=ctx.strategy_spec,
        risk_cfg=ctx.risk_cfg,
    )

    snapshot = resolve_current_generation(ctx.output_root)
    catalog_keys = {item["catalog_key"] for item in snapshot.manifest["artifacts"]}
    assert snapshot.generation_id == ctx.run_id
    assert {
        "artifact_manifest",
        "compiled_plan",
        "decision_artifacts",
        "research_audit",
        "robustness_report",
        "run_metadata",
    }.issubset(catalog_keys)
    assert [
        tuple(item[key] for key in ("relative_path", "catalog_key", "owner", "schema_version", "required"))
        for item in snapshot.manifest["artifacts"]
    ] == [
        ("run_meta/run_protocol_test.json", "run_metadata", "app.session_metadata", 2, True),
        ("run_meta/run_protocol_test_artifact_manifest.json", "artifact_manifest", "app.session_metadata", 2, True),
        ("run_meta/run_protocol_test_audit_research.json", "research_audit", "app.session_metadata", 2, True),
        ("run_meta/run_protocol_test_compiled_plan.json", "compiled_plan", "app.session_metadata", 2, True),
        ("run_meta/run_protocol_test_robustness.json", "robustness_report", "app.diagnostics_service", 2, True),
        ("signal_data/merged_signals.csv", "decision_artifacts", "backtest.decisions", 2, True),
    ]
    assert meta["artifact_generation"]["generation_id"] == ctx.run_id
    assert Path(meta["artifact_generation"]["current_pointer_path"]) == current_pointer_path(ctx.output_root)
    assert not has_pending_generation(ctx.output_root, ctx.run_id)
    inspection = inspect_artifact_generation(ctx.output_root)
    assert inspection["ok"] is True
    assert inspection["artifact_generation"]["generation_id"] == ctx.run_id
    assert inspection["artifact_generation"]["artifact_count"] >= 6


def test_protocol_failure_aborts_pending_generation_without_switching_current(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = build_run_protocol_context(tmp_path)
    core_path = ctx.cfg.paths.signal_data / "merged_signals.csv"
    core_path.parent.mkdir(parents=True, exist_ok=True)
    core_path.write_text("trade_date,stock_code\n", encoding="utf-8")
    stage_artifact_generation(
        ctx.output_root,
        ctx.run_id,
        (
            ArtifactSource(
                path=core_path,
                relative_path="signal_data/merged_signals.csv",
                catalog_key="decision_artifacts",
            ),
        ),
    )
    monkeypatch.setattr(
        "app.session_metadata.write_completed_run_protocol_artifacts",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("protocol write failed")),
    )

    with pytest.raises(ArtifactGenerationError, match="protocol artifacts failed"):
        write_completed_metadata(ctx, result=None)

    assert not current_pointer_path(ctx.output_root).exists()
    assert not has_pending_generation(ctx.output_root, ctx.run_id)
