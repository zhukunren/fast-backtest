"""Factory for building concrete LLM clients from config."""

from __future__ import annotations

from config import AIConfig

from .llm_client import LLMClient
from .anthropic_client import AnthropicClient
from .openai_client import OpenAIClient
from .qwen_client import QwenClient


def build_llm_client(cfg_ai: AIConfig) -> LLMClient:
    provider = str(cfg_ai.provider or "qwen").strip().lower()

    if provider in {"qwen", "dashscope"}:
        return QwenClient(
            api_key=cfg_ai.api_key,
            model=cfg_ai.model,
            base_url=cfg_ai.base_url,
            timeout_sec=cfg_ai.timeout_sec,
        )

    if provider in {"anthropic", "claude"}:
        return AnthropicClient(
            api_key=cfg_ai.api_key,
            model=cfg_ai.model,
            base_url=cfg_ai.base_url or "https://api.anthropic.com",
            timeout_sec=cfg_ai.timeout_sec,
        )

    if provider in {"openai", "codex", "openai_compatible", "compatible"}:
        return OpenAIClient(
            api_key=cfg_ai.api_key,
            model=cfg_ai.model,
            base_url=cfg_ai.base_url,
            timeout_sec=cfg_ai.timeout_sec,
        )

    raise ValueError(f"不支持的 AI provider: {cfg_ai.provider!r}")
