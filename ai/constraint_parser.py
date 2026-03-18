"""[核心AI组件] 约束条件解析器

负责将自然语言约束条件转换为结构化的 Constraint 对象
供 IterationEngine 用于优化循环中的目标检查

支持的约束条件:
  - 累计收益率 (cum_return): >= 50%, > 100% 等
  - 最大回撤 (max_drawdown): < 30%, <= 25% 等
  - 夏普比率 (sharpe_ratio): > 1.5, >= 2.0 等
  - 胜率 (win_rate): > 60%, >= 55% 等

使用示例:
    from ai import ConstraintParser

    parser = ConstraintParser()
    constraints = parser.parse(
        "累计收益率 > 50%, 最大回撤 < 30%, 夏普比率 > 1.5"
    )

    for c in constraints:
        print(f"{c.metric} {c.op} {c.value}")

详见: docs/ai/AI_ARCHITECTURE.md -> ConstraintParser
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class Constraint:
    """优化约束条件"""

    metric: str  # 指标名（cum_return, max_drawdown等）
    op: str  # 操作符（>=, >, <=, <）
    value: float  # 目标值（小数形式，如1.0表示100%）
    raw: str  # 原始文本


class ConstraintParser:
    """约束解析器"""

    # 支持的指标映射
    METRIC_PATTERNS = {
        "cum_return": r"(累计收益率|累计收益|总收益率|总收益|收益率|cum_return)",
        "max_drawdown": r"(最大回撤|回撤|最大回撤率|max_drawdown)",
        "sharpe_ratio": r"(夏普比率|夏普|Sharpe|sharpe_ratio)",
        "win_rate": r"(胜率|盈利概率|win_rate)",
    }

    # 操作符映射
    OP_MAP = {
        ">=": [">=", "不少于", "不低于", "至少", "大于等于"],
        ">": [">", "大于", "超过", "高于"],
        "<=": ["<=", "不超过", "不高于", "至多", "小于等于"],
        "<": ["<", "小于", "低于"],
    }

    def parse(self, text: str) -> List[Constraint]:
        """
        解析约束条件

        Args:
            text: 用户输入文本，例如 "收益率>100%，回撤<10%"

        Returns:
            约束列表

        Raises:
            ValueError: 无法解析任何约束
        """
        constraints = []

        # 遍历每个指标
        for metric_name, metric_pattern in self.METRIC_PATTERNS.items():
            # 遍历每个操作符
            for op_normalized, op_variants in self.OP_MAP.items():
                # 构建正则表达式
                op_pattern = "|".join(re.escape(v) for v in op_variants)
                pattern = rf"{metric_pattern}\s*({op_pattern})\s*([0-9]+(?:\.[0-9]+)?%?)"

                for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                    raw_value = match.group(3)

                    # 解析数值（支持百分号）
                    value = self._parse_value(raw_value)

                    constraints.append(
                        Constraint(
                            metric=metric_name,
                            op=op_normalized,
                            value=value,
                            raw=match.group(0),
                        )
                    )

        if not constraints:
            raise ValueError(
                f"无法解析约束条件: {text}\n"
                f"支持的格式示例: '收益率>100%', '最大回撤<10%', '夏普比率>=2'"
            )

        return self._dedupe_constraints(constraints)

    def _dedupe_constraints(self, constraints: List[Constraint]) -> List[Constraint]:
        """同指标同操作符去重，保留更严格的阈值"""
        out: dict[tuple[str, str], Constraint] = {}
        for c in constraints:
            key = (c.metric, c.op)
            existing = out.get(key)
            if existing is None:
                out[key] = c
                continue
            out[key] = self._pick_stricter(existing, c)
        return list(out.values())

    def _pick_stricter(self, a: Constraint, b: Constraint) -> Constraint:
        """比较两个同(op,metric)约束，返回更严格者"""
        if a.op in (">", ">="):
            return a if a.value >= b.value else b
        if a.op in ("<", "<="):
            return a if a.value <= b.value else b
        return a

    def _parse_value(self, raw: str) -> float:
        """解析数值（支持百分号）"""
        raw = raw.strip()
        if raw.endswith("%"):
            # 百分数转小数（100% → 1.0）
            return float(raw[:-1]) / 100.0
        else:
            # 普通数字
            return float(raw)
