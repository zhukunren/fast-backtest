"""[核心AI组件] Qwen API客户端（OpenAI兼容格式）

这是AI引擎的基础通信层，负责：
- 与Qwen API通信
- 消息格式转换（OpenAI兼容）
- 错误处理和重试

使用示例:
    from ai import QwenClient
    from config import get_config

    cfg = get_config()
    client = QwenClient(
        api_key=cfg.ai_api_key,
        model="qwen-plus",
        base_url="https://api.qwenai.com"
    )

    response = client.chat(
        messages=[{"role": "user", "content": "帮我写个RSI策略"}],
        temperature=0.2,
        max_tokens=2500
    )
    print(response)

配置来源: config/config.ini [ai] 部分或环境变量
详见: docs/ai/AI_ARCHITECTURE.md -> QwenClient
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass
class QwenClient:
    """Qwen API客户端（OpenAI兼容格式）"""

    api_key: str
    model: str
    base_url: str
    timeout_sec: int = 120

    def chat(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 2500,
    ) -> str:
        """
        调用Qwen聊天API

        Args:
            messages: 消息列表 [{"role": "user", "content": "..."}]
            temperature: 生成温度 0.0-1.0
            max_tokens: 最大token数

        Returns:
            API响应内容（字符串）

        Raises:
            RuntimeError: API错误或网络错误
        """
        if not self.api_key:
            raise ValueError("API key为空，请设置config.ini [ai] api_key")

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
            raise RuntimeError(f"Qwen API错误 {e.code}: {error_body}") from None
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
            raise RuntimeError(
                f"解析响应失败: {e}, body: {body[:200]}"
            ) from None
