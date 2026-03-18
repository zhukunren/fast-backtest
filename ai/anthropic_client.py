"""Anthropic Claude API client (Messages API).

Implements LLMClient protocol for Claude models.

Usage:
    from ai.anthropic_client import AnthropicClient

    client = AnthropicClient(
        api_key="sk-ant-...",
        model="claude-sonnet-4-20250514",
    )
    response = client.chat(
        messages=[{"role": "user", "content": "Write a momentum strategy"}],
        temperature=0.2,
        max_tokens=8192,
    )
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass
class AnthropicClient:
    """Anthropic Claude Messages API client."""

    api_key: str
    model: str
    base_url: str = "https://api.anthropic.com"
    timeout_sec: int = 180

    def chat(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 8192,
    ) -> str:
        if not self.api_key:
            raise ValueError(
                "Anthropic API key is empty. Set ANTHROPIC_API_KEY env var "
                "or configure [ai] api_key / api_key_env."
            )

        # Anthropic Messages API uses /v1/messages
        url = self.base_url.rstrip("/") + "/v1/messages"

        # Convert OpenAI-style messages to Anthropic format:
        # - Extract system message separately
        # - Keep user/assistant messages in the messages array
        system_text = None
        api_messages = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "system":
                system_text = content
            else:
                api_messages.append({"role": role, "content": content})

        # Anthropic requires messages to start with "user" role
        if api_messages and api_messages[0]["role"] != "user":
            api_messages.insert(0, {"role": "user", "content": "Please proceed."})

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": api_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if system_text:
            payload["system"] = system_text

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            error_body = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(
                f"Anthropic API error {e.code}: {error_body}"
            ) from None
        except urllib.error.URLError as e:
            raise RuntimeError(f"Network request failed: {e}") from None
        except Exception as e:
            raise RuntimeError(f"Request error: {e}") from None

        try:
            data = json.loads(body)
            content_blocks = data.get("content", [])
            if not content_blocks:
                raise RuntimeError(f"API response missing content: {data}")
            # Extract text from content blocks
            texts = []
            for block in content_blocks:
                if isinstance(block, dict) and block.get("type") == "text":
                    texts.append(block["text"])
                elif isinstance(block, str):
                    texts.append(block)
            if not texts:
                raise RuntimeError(f"API response has no text blocks: {data}")
            return "\n".join(texts)
        except (json.JSONDecodeError, KeyError, IndexError) as e:
            raise RuntimeError(
                f"Failed to parse response: {e}, body: {body[:300]}"
            ) from None
