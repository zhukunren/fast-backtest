from __future__ import annotations

from pathlib import Path

import pytest

from ai.client_factory import build_llm_client
from ai.iteration_engine import IterationEngine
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
