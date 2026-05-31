from __future__ import annotations

import ast
import re
from pathlib import Path
from textwrap import dedent
from typing import Any, Mapping

from .llm_client import LLMClient


_PYTHON_FENCE_RE = re.compile(r"```(?:python|py)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_REQUIRED_FUNCTIONS = {"build_panel_features", "build_v2_signals"}
_BANNED_IMPORT_ROOTS = {
    "builtins",
    "ctypes",
    "importlib",
    "multiprocessing",
    "os",
    "pathlib",
    "requests",
    "shutil",
    "socket",
    "subprocess",
    "sys",
    "threading",
    "urllib",
}
_BANNED_CALL_NAMES = {
    "__import__",
    "breakpoint",
    "compile",
    "eval",
    "exec",
    "globals",
    "input",
    "locals",
    "open",
    "vars",
}
_BANNED_ATTR_NAMES = {
    "__bases__",
    "__builtins__",
    "__class__",
    "__closure__",
    "__code__",
    "__dict__",
    "__globals__",
    "__getattribute__",
    "__mro__",
    "__subclasses__",
}


DEFAULT_SIGNAL_CONTRACT: dict[str, Any] = {
    "module_purpose": "V2-native panel signal strategy. It produces ranked SignalIntent events only.",
    "required_exports": ("STRATEGY_META", "build_panel_features(panel)", "build_v2_signals(panel)"),
    "allowed_imports": ("numpy as np", "pandas as pd"),
    "input_panel_required_columns": ("trade_date", "stock_code", "open", "high", "low", "close", "volume"),
    "output_required_columns": ("trade_date", "stock_code", "side", "score"),
    "output_allowed_side_values": ("long", "exit_long"),
    "constraints": (
        "Do not define class Strategy or trade_function.",
        "Do not read files, databases, network resources, environment variables, or config.",
        "Sort by ['stock_code', 'trade_date'] before rolling, expanding, diff, pct_change, or shift.",
        "Use groupby('stock_code') for time-series features and groupby('trade_date') for cross-sectional ranks.",
        "Return only event rows from build_v2_signals(panel), not the full daily panel.",
        "No future data: never use negative shift, centered rolling, or future-looking joins.",
        "The score column must be numeric; higher score means higher priority.",
    ),
    "example_request": "MA5 > MA10 and volume rank pct <= 20% emits long; MA5 < MA10 emits exit_long.",
}


class V2SignalGenerator:
    """Generate template-constrained V2-native panel signal strategy modules."""

    def __init__(
        self,
        client: LLMClient,
        *,
        temperature: float = 0.2,
        max_tokens: int = 3000,
    ) -> None:
        self.client = client
        self.temperature = temperature
        self.max_tokens = max_tokens

    def generate(
        self,
        request: str,
        *,
        name: str = "ai_v2_signal_strategy",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        prompt = self._build_prompt(request=request, name=name)
        response = self.client.chat(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "你是 Engine V2 原生信号策略生成器。只输出一个完整 Python 模块，"
                        "不要输出解释文字。"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=self.max_tokens if max_tokens is None else max_tokens,
        )
        code = extract_signal_strategy_code(response)
        validate_signal_strategy_code(code)
        return {"code": code, "contract": DEFAULT_SIGNAL_CONTRACT}

    def _build_prompt(self, *, request: str, name: str) -> str:
        return dedent(
            f"""
            请根据用户需求生成 Engine V2 原生 panel 信号策略 Python 模块。

            策略名称:
            {name}

            用户需求:
            {request}

            合约:
            {DEFAULT_SIGNAL_CONTRACT}

            输出要求:
            1. 只输出 Python 代码，不要 Markdown 解释。
            2. 必须导入 numpy as np 和 pandas as pd。
            3. 必须定义 STRATEGY_META、build_panel_features(panel)、build_v2_signals(panel)。
            4. 不要定义 class Strategy，不要定义 trade_function。
            5. build_v2_signals(panel) 返回 DataFrame，至少包含 trade_date、stock_code、side、score。
            6. side 只使用 long / exit_long；score 越大优先级越高。
            7. rolling/shift 前必须按 stock_code/trade_date 排序；禁止未来函数。
            8. 可以用 groupby('trade_date') 计算横截面排名。
            """
        ).strip()


def extract_signal_strategy_code(text: str) -> str:
    body = str(text or "").strip()
    fence = _PYTHON_FENCE_RE.search(body)
    if fence:
        body = fence.group(1).strip()
    if not body:
        raise ValueError("v2_signal_code_invalid: empty response")
    if body.startswith("```"):
        raise ValueError("v2_signal_code_invalid: unresolved markdown fence")
    ast.parse(body)
    return body


def validate_signal_strategy_code(code: str) -> None:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(f"v2_signal_code_invalid: {exc}") from None

    functions = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    missing = sorted(_REQUIRED_FUNCTIONS - functions, key=str.casefold)
    if missing:
        raise ValueError(f"v2_signal_contract_invalid: missing function(s) {missing}")

    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Strategy":
            raise ValueError("v2_signal_contract_invalid: class Strategy is not allowed")
        if isinstance(node, ast.FunctionDef) and node.name == "trade_function":
            raise ValueError("v2_signal_contract_invalid: trade_function is not allowed")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                _validate_import_root(alias.name)
        elif isinstance(node, ast.ImportFrom):
            _validate_import_root(str(node.module or ""))
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _BANNED_CALL_NAMES:
                raise ValueError(f"v2_signal_unsafe_call: {node.func.id}")
            if isinstance(node.func, ast.Attribute) and node.func.attr in _BANNED_ATTR_NAMES:
                raise ValueError(f"v2_signal_unsafe_attr: {node.func.attr}")
            if _is_negative_shift_call(node):
                raise ValueError("v2_signal_future_leak: negative shift is not allowed")
        elif isinstance(node, ast.Attribute):
            if node.attr in _BANNED_ATTR_NAMES or node.attr.startswith("__"):
                raise ValueError(f"v2_signal_unsafe_attr: {node.attr}")
        elif isinstance(node, ast.Name):
            if node.id.startswith("__"):
                raise ValueError(f"v2_signal_unsafe_name: {node.id}")


def render_signal_module(code: str) -> str:
    validate_signal_strategy_code(code)
    return code.rstrip() + "\n"


def write_signal_module(code: str, path: Path | str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_signal_module(code), encoding="utf-8")
    return target


def _validate_import_root(module_name: str) -> None:
    root = str(module_name or "").split(".", 1)[0]
    if root in _BANNED_IMPORT_ROOTS:
        raise ValueError(f"v2_signal_unsafe_import: {module_name}")


def _is_negative_shift_call(node: ast.Call) -> bool:
    if not isinstance(node.func, ast.Attribute) or node.func.attr != "shift":
        return False
    if node.args and _is_negative_number_node(node.args[0]):
        return True
    for keyword in node.keywords:
        if keyword.arg in {"periods", "n"} and _is_negative_number_node(keyword.value):
            return True
    return False


def _is_negative_number_node(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value) < 0
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return True
    return False


__all__ = [
    "DEFAULT_SIGNAL_CONTRACT",
    "V2SignalGenerator",
    "extract_signal_strategy_code",
    "render_signal_module",
    "validate_signal_strategy_code",
    "write_signal_module",
]
