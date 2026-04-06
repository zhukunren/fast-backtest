from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from ai.client_factory import build_llm_client
from ai.iteration_engine import IterationEngine, MAX_ALLOWED_CANDIDATES
from ai.openai_client import OpenAIClient
from ai.qwen_client import QwenClient
from config import AIConfig


pytestmark = pytest.mark.unit


def _make_ai_cfg(provider: str) -> AIConfig:
    return AIConfig(
        provider=provider,
        api_key="test-key",
        model="test-model",
        base_url="https://example.com/v1",
        temperature=0.2,
        max_tokens=512,
        timeout_sec=30,
        max_iters=2,
        candidates_per_iter=1,
        candidate_gen_workers=0,
        output_dir="output/ai_runs",
        promote_on_success=False,
    )


def test_build_llm_client_qwen():
    client = build_llm_client(_make_ai_cfg("qwen"))
    assert isinstance(client, QwenClient)


def test_build_llm_client_openai_aliases():
    for provider in ("openai", "codex", "openai_compatible", "compatible"):
        client = build_llm_client(_make_ai_cfg(provider))
        assert isinstance(client, OpenAIClient)


def test_build_llm_client_unknown_provider_raises():
    cfg = _make_ai_cfg("unknown_provider")
    try:
        build_llm_client(cfg)
    except ValueError as e:
        assert "不支持的 AI provider" in str(e)
    else:
        raise AssertionError("expected ValueError for unknown provider")


class _DummyClient:
    def chat(self, messages, *, temperature=0.2, max_tokens=2500):  # pragma: no cover - only for signature
        return "pass"


def test_iteration_engine_candidate_temperature_spread(tmp_path):
    engine = IterationEngine(
        _DummyClient(),
        template_path=Path("strategies/templates/template.py"),
        output_base_dir=tmp_path / "ai_runs",
    )
    t1 = engine._candidate_temperature(0.2, 1, 3)
    t2 = engine._candidate_temperature(0.2, 2, 3)
    t3 = engine._candidate_temperature(0.2, 3, 3)
    assert t1 < t2 < t3
    assert 0.0 <= t1 <= 0.95
    assert 0.0 <= t2 <= 0.95
    assert 0.0 <= t3 <= 0.95


def test_iteration_engine_resolve_candidate_generation_runtime_caps_and_bounds(tmp_path):
    engine = IterationEngine(
        _DummyClient(),
        template_path=Path("strategies/templates/template.py"),
        output_base_dir=tmp_path / "ai_runs",
    )
    cfg = SimpleNamespace(
        ai=SimpleNamespace(
            candidates_per_iter=MAX_ALLOWED_CANDIDATES + 5,
            candidate_gen_workers=0,
        )
    )

    with patch.object(engine.logger, "warning") as warning_mock:
        candidate_count, candidate_gen_workers = engine._resolve_candidate_generation_runtime(
            cfg,
            candidate_count=None,
            candidate_gen_workers=MAX_ALLOWED_CANDIDATES + 3,
        )

    assert candidate_count == MAX_ALLOWED_CANDIDATES
    assert candidate_gen_workers == MAX_ALLOWED_CANDIDATES
    warning_mock.assert_called_once()


def test_iteration_engine_generate_iteration_candidates_collects_errors_by_candidate(tmp_path):
    engine = IterationEngine(
        _DummyClient(),
        template_path=Path("strategies/templates/template.py"),
        output_base_dir=tmp_path / "ai_runs",
    )

    def _fake_generate(request, constraints, **kwargs):
        _ = request, constraints
        temperature = float(kwargs["temperature"])
        if temperature > 0.25:
            raise RuntimeError("boom")
        return f"code@{temperature:.2f}"

    engine.generator = SimpleNamespace(generate=_fake_generate)
    generated = engine._generate_iteration_candidates(
        request="make strategy",
        constraints=[],
        prev_code=None,
        prev_metrics=None,
        failures=None,
        iteration=2,
        base_temp=0.2,
        candidate_count=3,
        candidate_gen_workers=2,
    )

    assert generated[1]["code"] == "code@0.12"
    assert generated[2]["code"] == "code@0.20"
    assert generated[3]["error"] == "boom"


def test_iteration_engine_resolve_failed_iteration_state_uses_record_errors_and_first_generated_code():
    engine = object.__new__(IterationEngine)

    failures, prev_code = engine._resolve_failed_iteration_state(
        candidate_count=3,
        candidate_records=[
            {"candidate": 1, "error": "syntax"},
            {"candidate": 2, "error": ""},
            {"candidate": 3, "error": "backtest"},
        ],
        generated={
            1: {"error": "syntax"},
            2: {"code": "first usable code"},
            3: {"code": "later code"},
        },
    )

    assert failures == ["syntax", "backtest"]
    assert prev_code == "first usable code"


def test_iteration_engine_select_iteration_records_prefers_best_candidate_and_constraint_winner():
    engine = object.__new__(IterationEngine)
    successful_candidates = [
        {"candidate": 1, "metrics": {"cum_return": 0.10}, "constraints_met": False},
        {"candidate": 2, "metrics": {"cum_return": 0.30}, "constraints_met": True},
        {"candidate": 3, "metrics": {"cum_return": 0.20}, "constraints_met": True},
    ]

    selected, winner = engine._select_iteration_records(successful_candidates)

    assert selected["candidate"] == 2
    assert winner is not None
    assert winner["candidate"] == 2


def test_iteration_engine_persist_success_candidate_writes_outputs_and_updates_meta(tmp_path):
    engine = object.__new__(IterationEngine)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    diagnostics_src = tmp_path / "winner_diagnostics.json"
    diagnostics_src.write_text('{"ok": true}', encoding="utf-8")
    winner = {
        "candidate": 2,
        "code": "def trade_function(df):\n    return df\n",
        "metrics": {"cum_return": 0.3},
        "diagnostics_file": str(diagnostics_src),
        "diagnostics": {"fallback": True},
    }
    meta = {"extra": {"status": "running"}}

    with patch("ai.iteration_engine.write_run_metadata") as write_meta_mock:
        final_path = engine._persist_success_candidate(
            run_dir=run_dir,
            name_hint="vip_strategy",
            winner=winner,
            meta=meta,
            iteration=4,
        )

    assert final_path == run_dir / "success" / "vip_strategy.py"
    assert final_path.read_text(encoding="utf-8") == winner["code"]
    assert (run_dir / "success" / "metrics.json").read_text(encoding="utf-8").strip()
    assert (run_dir / "success" / "diagnostics.json").read_text(encoding="utf-8") == '{"ok": true}'
    assert meta["extra"]["status"] == "success"
    assert meta["extra"]["best_iteration"] == 4
    assert meta["extra"]["best_metrics"] == {"cum_return": 0.3}
    assert meta["extra"]["best_candidate"] == 2
    write_meta_mock.assert_called_once_with(run_dir, meta, filename="run_meta.json")


def test_iteration_engine_serialize_iteration_candidates_drops_code_only():
    engine = object.__new__(IterationEngine)

    serialized = engine._serialize_iteration_candidates(
        [
            {"candidate": 1, "status": "ok", "code": "print(1)", "metrics": {"cum_return": 0.1}},
            {"candidate": 2, "status": "error", "error": "boom"},
        ]
    )

    assert serialized == [
        {"candidate": 1, "status": "ok", "metrics": {"cum_return": 0.1}},
        {"candidate": 2, "status": "error", "error": "boom"},
    ]


def test_iteration_engine_build_iteration_history_entry_preserves_selected_state_and_serialized_candidates():
    engine = object.__new__(IterationEngine)
    candidate_records = [
        {"candidate": 1, "status": "ok", "code": "alpha", "metrics": {"cum_return": 0.1}},
        {"candidate": 2, "status": "generation_error", "error": "boom"},
    ]

    entry = engine._build_iteration_history_entry(
        iteration=3,
        candidate_count=2,
        selected_candidate=1,
        metrics={"cum_return": 0.1},
        constraints_met=False,
        failures=["drawdown too high"],
        candidate_records=candidate_records,
    )

    assert entry == {
        "iteration": 3,
        "candidate_count": 2,
        "selected_candidate": 1,
        "metrics": {"cum_return": 0.1},
        "constraints_met": False,
        "failures": ["drawdown too high"],
        "candidates": [
            {"candidate": 1, "status": "ok", "metrics": {"cum_return": 0.1}},
            {"candidate": 2, "status": "generation_error", "error": "boom"},
        ],
    }


def test_iteration_engine_build_failed_run_result_updates_meta_and_returns_iteration_result(tmp_path):
    engine = object.__new__(IterationEngine)
    engine.logger = SimpleNamespace(warning=lambda *args, **kwargs: None)
    run_dir = tmp_path / "run_001"
    run_dir.mkdir()
    meta = {"extra": {"status": "running"}}
    iterations = [{"iteration": 1, "metrics": {"cum_return": 0.1}}]

    with patch("ai.iteration_engine.write_run_metadata") as write_meta_mock:
        result = engine._build_failed_run_result(
            run_dir=run_dir,
            meta=meta,
            iterations=iterations,
            best_iteration=2,
            best_metrics={"cum_return": 0.2},
        )

    assert result.success is False
    assert result.iterations == iterations
    assert result.best_metrics == {"cum_return": 0.2}
    assert result.best_iteration == 2
    assert result.final_strategy_path is None
    assert result.run_dir == run_dir
    assert meta["extra"]["status"] == "failed"
    assert meta["extra"]["best_iteration"] == 2
    assert meta["extra"]["best_metrics"] == {"cum_return": 0.2}
    write_meta_mock.assert_called_once_with(run_dir, meta, filename="run_meta.json")


def test_iteration_engine_build_candidate_record_omits_unset_fields_and_preserves_optional_values():
    engine = object.__new__(IterationEngine)

    minimal = engine._build_candidate_record(
        candidate=1,
        status="generation_error",
        error="boom",
    )
    full = engine._build_candidate_record(
        candidate=2,
        status="ok",
        temperature=0.2,
        metrics={"cum_return": 0.3},
        diagnostics={"issue_count": 0},
        diagnostics_file="diag.json",
        constraints_met=True,
        failures=["none"],
        strategy_path="winner.py",
        code="print('ok')",
    )

    assert minimal == {
        "candidate": 1,
        "status": "generation_error",
        "error": "boom",
    }
    assert full == {
        "candidate": 2,
        "status": "ok",
        "temperature": 0.2,
        "metrics": {"cum_return": 0.3},
        "diagnostics": {"issue_count": 0},
        "diagnostics_file": "diag.json",
        "constraints_met": True,
        "failures": ["none"],
        "strategy_path": "winner.py",
        "code": "print('ok')",
    }


def test_iteration_engine_validate_generated_strategy_code_applies_static_structure_guard() -> None:
    engine = object.__new__(IterationEngine)
    cfg = SimpleNamespace(ai=SimpleNamespace(static_validate=True))

    with (
        patch("ai.iteration_engine.validate_strategy_code_security") as security_mock,
        patch("ai.iteration_engine.validate_strategy_structure", return_value=["missing Strategy"]) as structure_mock,
    ):
        with pytest.raises(ValueError, match="missing Strategy"):
            engine._validate_generated_strategy_code(
                code="def helper():\n    return 1\n",
                cfg=cfg,
                source="run_001:iter_001:cand_001",
            )

    security_mock.assert_called_once_with(
        "def helper():\n    return 1\n",
        source="run_001:iter_001:cand_001",
    )
    structure_mock.assert_called_once()


def test_iteration_engine_validate_generated_strategy_code_skips_structure_when_disabled() -> None:
    engine = object.__new__(IterationEngine)
    cfg = SimpleNamespace(ai=SimpleNamespace(static_validate=False))

    with (
        patch("ai.iteration_engine.validate_strategy_code_security") as security_mock,
        patch("ai.iteration_engine.validate_strategy_structure") as structure_mock,
    ):
        engine._validate_generated_strategy_code(
            code="def helper():\n    return 1\n",
            cfg=cfg,
            source="run_001:iter_001:cand_002",
        )

    security_mock.assert_called_once()
    structure_mock.assert_not_called()


def test_iteration_engine_persist_candidate_backtest_artifacts_writes_metrics_and_optional_diagnostics(tmp_path: Path) -> None:
    engine = object.__new__(IterationEngine)
    cand_dir = tmp_path / "cand_001"
    cand_dir.mkdir()

    diagnostics_path = engine._persist_candidate_backtest_artifacts(
        cand_dir=cand_dir,
        metrics={"cum_return": 0.25},
        diagnostic_report={"feedback_lines": ["ok"]},
    )

    assert (cand_dir / "metrics.json").read_text(encoding="utf-8").strip()
    assert diagnostics_path == cand_dir / "diagnostics.json"
    assert diagnostics_path.read_text(encoding="utf-8").strip()

    second_dir = tmp_path / "cand_002"
    second_dir.mkdir()
    no_diag_path = engine._persist_candidate_backtest_artifacts(
        cand_dir=second_dir,
        metrics={"cum_return": 0.10},
        diagnostic_report=None,
    )

    assert (second_dir / "metrics.json").read_text(encoding="utf-8").strip()
    assert no_diag_path is None
    assert not (second_dir / "diagnostics.json").exists()


def test_iteration_engine_collect_diagnostic_feedback_filters_blank_entries() -> None:
    engine = object.__new__(IterationEngine)

    feedback = engine._collect_diagnostic_feedback(
        {
            "feedback_lines": [
                "first",
                "  ",
                None,
                123,
                "second",
            ]
        }
    )

    assert feedback == ["first", "123", "second"]
    assert engine._collect_diagnostic_feedback(None) == []
