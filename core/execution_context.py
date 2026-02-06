from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .execution_policy import get_execution_policy


@dataclass(frozen=True)
class ExecutionContext:
    """显式携带执行策略等上下文，避免隐式全局依赖。"""

    execution_policy: Any


def get_execution_context(cfg=None) -> ExecutionContext:
    """构造包含当前执行策略的上下文。"""
    return ExecutionContext(execution_policy=get_execution_policy(cfg))
