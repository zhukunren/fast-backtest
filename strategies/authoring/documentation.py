"""Render the compact author catalog from the canonical capability registry."""

from __future__ import annotations

from pathlib import PurePosixPath

from .capabilities import capability_payload
from .capability_details import public_capability_record


def render_capability_catalog() -> str:
    records = capability_payload(runtime_id="v1")["capabilities"]
    lines = [
        "# 完整能力目录",
        "",
        "Status: generated canonical capability index",
        "",
        "本页由能力注册表生成，不手工维护第二份清单。目录顺序不代表方法偏好或搜索顺序；",
        "已定义的 schema 不一定由当前引擎执行，也不证明输入已经提供。按固定任务条件查询实际状态。",
        "共同作者规则见 [CONTRACT](CONTRACT.md)，默认流程见 [README](README.md)。",
        "",
        "```powershell",
        "python tools/codex_strategy.py contract --portfolio-engine <fixed_engine> --run-mode <fixed_mode> --capability <id> --json",
        "python tools/codex_strategy.py contract --start-time <yyyymmdd> --end-time <yyyymmdd> --portfolio-engine <fixed_engine> --run-mode <fixed_mode> --compose <id1,id2> --json",
        "```",
        "",
        "声明原始输入依赖时可重复添加 `--input-field <field>`。普通修改无需重复发现能力。",
        "Web 使用同源的 `get_capability` / `explain_composition`；详细参数由运行时公开合同提供。",
        "",
        "| 能力 ID | 用途 | 接入阶段 | 按需详情 |",
        "| --- | --- | --- | --- |",
    ]
    for record in sorted(records, key=lambda item: item["id"].casefold()):
        public = public_capability_record(record, {"run_mode": "curve", "portfolio_engine": "legacy"})
        reference = PurePosixPath(record["recipe"]).relative_to("strategies/templates").as_posix()
        summary = str(record["summary"]).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{record['id']}` | {summary} | `{public['execution_stage']}` | [详情]({reference}) |")
    lines.extend(
        [
            "",
            "阶段列表示普通接口的接入位置；实际模式、依赖和计划拓扑以任务合同及 `compile` 解释为准。",
            "自定义因果时序、截面和市场状态公式可通过现有 feature hooks 实现，不受目录中内置操作限制。",
            "涉及新的数据 provider 或执行语义时，必须核对真实运行能力；不能用占位声明代替实际接线。",
            "",
            "## 维护",
            "",
            "修改能力注册表或详情路由后重新生成本页。作者门禁会比较生成结果并检查链接和能力 ID。",
            "",
            "```powershell",
            "python -c \"from pathlib import Path; from strategies.authoring.documentation import render_capability_catalog; Path('strategies/templates/CAPABILITIES.md').write_text(render_capability_catalog(), encoding='utf-8')\"",
            "```",
            "",
        ]
    )
    return "\n".join(lines)
