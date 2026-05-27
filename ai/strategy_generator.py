"""[核心AI组件] 策略代码生成器

将提示词和约束条件转换为可执行的Python策略代码

核心功能:
  1. generate(prompt, constraints) - 生成初始策略代码
  2. refine(code, feedback, constraints) - 根据回测结果迭代改进

编辑块 (可被AI修改的代码段):
  - market_features: 全市场横截面排名特征
  - indicators: 技术指标计算
  - topn_features: TopN排名特征
  - timing_filter: 市场时机过滤
  - conditions: 买卖信号条件

使用示例:
    from ai import StrategyGenerator, QwenClient
    from pathlib import Path

    client = QwenClient(...)
    gen = StrategyGenerator(
        client=client,
        template_path=Path("strategies/templates/basic.py")
    )

    code = gen.generate(
        prompt="基于RSI和MACD的均值回归策略，适合高波动性股票",
        constraints=[...] # Constraint对象列表
    )

    # 根据回测反馈迭代
    improved_code = gen.refine(
        code=code,
        feedback="夏普比率太低，需要改进风险控制",
        constraints=[...]
    )

详见: docs/ai/AI_ARCHITECTURE.md -> StrategyGenerator
"""

from __future__ import annotations

import ast
import re
import textwrap
from pathlib import Path
from typing import Dict, List, Optional

from .constraint_parser import Constraint
from .llm_client import LLMClient

_CODE_FENCE_RE = re.compile(r"```(?:python)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

_SANITIZE_REPLACEMENTS = {
    "\u201c": '"',
    "\u201d": '"',
    "\u2018": "'",
    "\u2019": "'",
    "\u00a0": " ",
    "\u2009": " ",
    "\u202f": " ",
    "\u3000": " ",
    "\u2212": "-",
    "\uff08": "(",
    "\uff09": ")",
    "\uff0c": ",",
    "\uff1a": ":",
    "\uff1b": ";",
    "\uff1d": "=",
    "\uff0e": ".",
    "\uff0f": "/",
    "\uff0b": "+",
    "\uff0d": "-",
    "\uff05": "%",
    "\uff1c": "<",
    "\uff1e": ">",
    "\uff01": "!",
    "\uff3b": "[",
    "\uff3d": "]",
    "\uff5b": "{",
    "\uff5d": "}",
}


def sanitize_generated_code(text: str) -> str:
    s = str(text or "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.lstrip("\ufeff")
    for ch in ("\u200b", "\u200c", "\u200d", "\u2060", "\ufeff"):
        s = s.replace(ch, "")
    for src, dst in _SANITIZE_REPLACEMENTS.items():
        s = s.replace(src, dst)
    s = _CTRL_CHAR_RE.sub("", s)
    s = s.replace("\t", "    ")
    return s.strip()


class StrategyGenerator:
    """策略代码生成器"""

    _EDITABLE_BLOCKS = (
        "index_code",
        "timing_filter",
        "market_features",
        "indicators",
        "topn_features",
        "timing",
        "conditions",
    )
    _OPTIONAL_EDITABLE_BLOCKS = {"market_features"}

    def __init__(
        self,
        client: LLMClient,
        template_path: Path,
        *,
        temperature: float = 0.2,
        max_tokens: int = 2500,
    ):
        self.client = client
        self.template_path = template_path
        self.template = template_path.read_text(encoding="utf-8")
        self.temperature = temperature
        self.max_tokens = max_tokens

    def generate(
        self,
        request: str,
        constraints: List[Constraint],
        *,
        prev_code: Optional[str] = None,
        prev_metrics: Optional[Dict[str, float]] = None,
        failures: Optional[List[str]] = None,
        iteration: int = 1,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """
        生成策略代码

        Args:
            request: 用户需求描述
            constraints: 约束条件列表
            prev_code: 上一轮生成的代码（用于迭代改进）
            prev_metrics: 上一轮的回测指标
            failures: 上一轮未满足的约束/错误
            iteration: 当前迭代次数
            temperature: 覆盖默认temperature
            max_tokens: 覆盖默认max_tokens

        Returns:
            完整的Python策略代码

        Raises:
            RuntimeError: 代码生成失败
        """
        prompt = self._build_prompt(
            request, constraints, prev_code, prev_metrics, failures, iteration
        )

        use_temperature = self.temperature if temperature is None else temperature
        use_max_tokens = self.max_tokens if max_tokens is None else max_tokens
        try:
            response = self.client.chat(
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个量化交易策略生成器。只输出完整Python代码。",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=use_temperature,
                max_tokens=use_max_tokens,
            )
        except Exception as e:
            raise RuntimeError(f"LLM调用失败: {e}") from None

        raw_code = self._extract_code(response)
        cleaned_code = sanitize_generated_code(raw_code)

        meta_src = self._extract_strategy_meta(cleaned_code)
        try:
            blocks = self._extract_editable_blocks(cleaned_code, allow_empty=True)
            rendered = self._render_template(blocks, meta_src=meta_src)
        except RuntimeError:
            # Fallback: LLM returned full code without <editable> tags.
            # If it compiles and contains trade_function, use it directly.
            rendered = self._fallback_direct_code(cleaned_code)

        return sanitize_generated_code(rendered)

    def _build_prompt(
        self,
        request: str,
        constraints: List[Constraint],
        prev_code: Optional[str],
        prev_metrics: Optional[Dict[str, float]],
        failures: Optional[List[str]],
        iteration: int,
    ) -> str:
        constraint_text = "\n".join(
            [
                f"- {c.metric} {c.op} {c.value:.2%}"
                if c.metric in ["cum_return", "max_drawdown", "win_rate"]
                else f"- {c.metric} {c.op} {c.value:.2f}"
                for c in constraints
            ]
        ).strip() or "（无）"

        prompt = f"""
你正在生成一个A股量化交易策略。请基于模板输出完整Python代码。

**用户需求**:
{request}

**优化目标**:
{constraint_text}

**重要规则**:
1. 只允许修改<editable>标签内的代码块（index_code/timing_filter/market_features/indicators/topn_features/timing/conditions），其余代码保持不变
2. 输出中必须保留所有 # <editable id="xxx"> 和 # </editable> 注释行，不要删除或修改这些标记
3. 不允许新增/删除类、函数、全局变量或导入
3. 不允许新增/删除类、函数、全局变量或导入
4. 不使用未来数据（shift只能用正数）
5. score列不能有NaN（使用fillna填充）
6. <editable>内不得出现import或文件/网络访问
7. 禁止 for/while 循环；只用向量化Series运算
8. 禁止使用 .iloc/.iat/.at/.values
9. 禁止 rolling(center=True) 与 bfill/backfill
10. 原始行情列仅有 open/high/low/close/volume/trade_date（已统一为小写）
11. shift/diff/pct_change 的周期必须是非负整数常量
12. 择时逻辑只允许在 index_code/timing_filter 内修改，必须生成 bool 的 time_ok
13. 禁止使用三引号或多行字符串；注释只用#单行
14. 仅输出完整的Python代码，不要包含Markdown或解释文字
15. STRATEGY_META中 board_index_codes 只能使用同花顺行业指数代码(如883300.TI)，不能使用市场指数(如399006.SZ)；建议保持 require_board_member=False 和 board_index_codes=[]
16. 如需全市场横截面排名，设置 STRATEGY_META["use_market_rank"]=True，build_market_features 的 market_features 块必须返回 market_rank_feature_col 对应的数值列，TopN 建议用 sort_spec=["+market_rank"]

**策略模板**:
[模板开始]
{self.template}
[模板结束]
"""

        if iteration > 1 and prev_metrics:
            prompt += f"\n**上一轮回测结果** (迭代 {iteration-1}):\n"
            for key, value in prev_metrics.items():
                if key in ["cum_return", "max_drawdown", "win_rate"]:
                    prompt += f"- {key}: {value:.2%}\n"
                elif isinstance(value, float):
                    prompt += f"- {key}: {value:.2f}\n"

        if failures:
            prompt += "\n**上轮错误/未满足项**:\n"
            for f in failures:
                prompt += f"- {f}\n"
            prompt += "\n请修复上述问题并严格按模板输出完整代码。\n"

        if prev_code:
            prev_blocks = self._extract_editable_blocks(prev_code, allow_empty=True)
            if prev_blocks:
                prompt += "\n**上一版代码块(供参考)**:\n"
                prompt += self._format_blocks(prev_blocks)

        prompt += "\n请输出完整的Python策略代码（不要截断）。"

        return prompt

    def _extract_code(self, response: str) -> str:
        fence_match = _CODE_FENCE_RE.search(response)
        if fence_match:
            return fence_match.group(1).strip()

        for token in (
            "from __future__ import",
            "import numpy",
            "import pandas",
            "from strategies.base import",
            "class Strategy",
        ):
            idx = response.find(token)
            if idx >= 0:
                return response[idx:].strip()

        return response.strip()

    def _extract_strategy_meta(self, code: str) -> Optional[str]:
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return None

        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                        src = ast.get_source_segment(code, node)
                        if src:
                            return src
            if isinstance(node, ast.ClassDef) and node.name == "Strategy":
                for stmt in node.body:
                    if isinstance(stmt, ast.Assign):
                        for target in stmt.targets:
                            if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                                src = ast.get_source_segment(code, stmt)
                                if src:
                                    return src
        return None

    def _render_template(self, blocks: Dict[str, str], *, meta_src: Optional[str]) -> str:
        code = self.template
        if meta_src:
            code = self._replace_strategy_meta(code, meta_src)

        for block_id in self._EDITABLE_BLOCKS:
            if block_id not in blocks:
                if block_id in self._OPTIONAL_EDITABLE_BLOCKS:
                    continue
                raise RuntimeError(f"缺少 <editable id=\"{block_id}\"> 代码块")
            try:
                code = self._replace_editable_block(code, block_id, blocks[block_id])
            except RuntimeError:
                if block_id in self._OPTIONAL_EDITABLE_BLOCKS:
                    continue
                raise

        return code

    def _replace_strategy_meta(self, template_code: str, meta_src: str) -> str:
        try:
            tree = ast.parse(template_code)
        except SyntaxError:
            return template_code

        meta_src = sanitize_generated_code(meta_src)
        meta_src = textwrap.dedent(meta_src).strip("\n")
        if not meta_src.strip().startswith("STRATEGY_META"):
            return template_code

        lines = template_code.splitlines()
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                        start = node.lineno - 1
                        end = (node.end_lineno - 1) if node.end_lineno else start
                        meta_lines = [line for line in meta_src.splitlines()]
                        return "\n".join(
                            lines[:start] + meta_lines + lines[end + 1 :]
                        ) + "\n"
            if isinstance(node, ast.ClassDef) and node.name == "Strategy":
                for stmt in node.body:
                    if isinstance(stmt, ast.Assign):
                        for target in stmt.targets:
                            if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                                start = stmt.lineno - 1
                                end = (stmt.end_lineno - 1) if stmt.end_lineno else start
                                indent = re.match(r"^(\s*)", lines[start]).group(1)
                                meta_lines = [
                                    (indent + line if line.strip() else line)
                                    for line in meta_src.splitlines()
                                ]
                                return "\n".join(
                                    lines[:start] + meta_lines + lines[end + 1 :]
                                ) + "\n"
        return template_code

    def _extract_editable_blocks(
        self, code: str, *, allow_empty: bool = False
    ) -> Dict[str, str]:
        blocks: Dict[str, str] = {}
        for block_id in self._EDITABLE_BLOCKS:
            block = self._extract_editable_block(code, block_id)
            if block is None:
                if block_id in self._OPTIONAL_EDITABLE_BLOCKS:
                    continue
                raise RuntimeError(f"未找到 <editable id=\"{block_id}\"> 代码块")
            if not block and not allow_empty:
                raise RuntimeError(f"未找到 <editable id=\"{block_id}\"> 代码块")
            blocks[block_id] = block
        return blocks

    def _is_block_start(self, line: str, block_id: str) -> bool:
        stripped = line.strip()
        return stripped in {
            f"# <editable id=\"{block_id}\">",
            f"#<editable id=\"{block_id}\">",
        }

    def _is_block_end(self, line: str) -> bool:
        stripped = line.strip()
        return stripped in {"# </editable>", "#</editable>"}

    def _extract_editable_block(self, code: str, block_id: str) -> Optional[str]:
        lines = code.splitlines()
        start = -1
        end = -1
        for i, line in enumerate(lines):
            if self._is_block_start(line, block_id):
                start = i
                continue
            if start >= 0 and self._is_block_end(line):
                end = i
                break
        if start < 0 or end < 0 or end <= start:
            return None
        block_lines = lines[start + 1 : end]
        return textwrap.dedent("\n".join(block_lines)).strip("\n")

    def _replace_editable_block(self, code: str, block_id: str, block: str) -> str:
        lines = code.splitlines()
        start = -1
        end = -1
        for i, line in enumerate(lines):
            if self._is_block_start(line, block_id):
                start = i
                continue
            if start >= 0 and self._is_block_end(line):
                end = i
                break

        if start < 0 or end < 0 or end <= start:
            raise RuntimeError(f"模板缺少 <editable id=\"{block_id}\"> 标记")

        indent = re.match(r"^(\s*)", lines[start]).group(1)
        block_clean = textwrap.dedent(block).strip("\n")
        new_lines: list[str] = []
        if block_clean:
            for raw in block_clean.splitlines():
                new_lines.append(f"{indent}{raw}".rstrip())

        merged = lines[: start + 1] + new_lines + lines[end:]
        return "\n".join(merged) + "\n"

    def _format_blocks(self, blocks: Dict[str, str]) -> str:
        def _wrap(block_id: str, content: str) -> str:
            return f'# <editable id="{block_id}">\n{content}\n# </editable>\n'

        return (
            _wrap("index_code", blocks.get("index_code", ""))
            + _wrap("timing_filter", blocks.get("timing_filter", ""))
            + _wrap("market_features", blocks.get("market_features", ""))
            + _wrap("indicators", blocks.get("indicators", ""))
            + _wrap("topn_features", blocks.get("topn_features", ""))
            + _wrap("timing", blocks.get("timing", ""))
            + _wrap("conditions", blocks.get("conditions", ""))
        )

    def _fallback_direct_code(self, code: str) -> str:
        """Fallback when LLM returns full code without <editable> tags.

        Validates that the code is syntactically valid and contains the
        required trade_function, then returns it as-is.
        """
        try:
            compile(code, "<strategy>", "exec")
        except SyntaxError as e:
            raise RuntimeError(f"Fallback: code has syntax error: {e}") from None

        if "trade_function" not in code:
            raise RuntimeError("Fallback: code missing trade_function")

        return code
