"""OpenAI API client (chat/completions)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass
class OpenAIClient:
    """OpenAI chat/completions client."""

    api_key: str
    model: str
    base_url: str = "https://api.openai.com/v1"
    timeout_sec: int = 120

    def chat(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 2500,
    ) -> str:
        if not self.api_key:
            raise ValueError("API key为空，请设置 OPENAI_API_KEY 或配置 [ai] api_key")

        url = self.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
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
            raise RuntimeError(f"OpenAI API错误 {e.code}: {error_body}") from None
        except urllib.error.URLError as e:
            raise RuntimeError(f"网络请求失败: {e}") from None
        except Exception as e:
            raise RuntimeError(f"请求异常: {e}") from None

        try:
            data = json.loads(body)
            choices = data.get("choices", [])
            if not choices:
                raise RuntimeError(f"API响应缺少choices: {data}")
            content = choices[0].get("message", {}).get("content")
            if not content:
                raise RuntimeError(f"API响应缺少content: {data}")
            return content
        except (json.JSONDecodeError, KeyError, IndexError) as e:
            raise RuntimeError(f"解析响应失败: {e}, body: {body[:200]}") from None
