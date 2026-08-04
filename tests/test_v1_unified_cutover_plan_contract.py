from __future__ import annotations

import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
PLAN_PATH = (
    ROOT
    / "docs"
    / "architecture"
    / "V1_UNIFIED_BREAKING_CUTOVER_PLAN_2026-07-28.md"
)
MANIFEST_PATH = ROOT / "web" / "strategy_publication_manifest.json"

pytestmark = pytest.mark.unit


def _read_plan() -> str:
    if not (ROOT / "config" / "config.ini").is_file():
        pytest.skip("internal workspace docs are not present in the public snapshot")
    return PLAN_PATH.read_text(encoding="utf-8")


def test_cutover_plan_is_short_fixed_scope_and_code_first() -> None:
    plan = _read_plan()

    for token in (
        "Status: active code-first implementation plan",
        "Scope: current publication manifest 7 products; Web curve/batch only",
        "Timebox: at most 2 working days or 16 implementation hours",
        "CLOSED = DONE | PARTIAL_COMPLETE | STOPPED_SCOPE_BLOCKER",
        "新增治理/审计/evidence 工具数固定为 `0`",
        "新增运行时兼容 wrapper 数固定为 `0`",
        "### S1：打通强制 panel 产品入口",
        "### S2：迁移四个缺 hook 产品",
        "### S3：切换 Web curve 与 cache",
        "### S4：收口和一次最终验证",
        "## 8. 关闭后可独立选择的改进",
    ):
        assert token in plan

    phase_headings = [
        "### S1：",
        "### S2：",
        "### S3：",
        "### S4：",
    ]
    phase_offsets = [plan.index(heading) for heading in phase_headings]
    assert phase_offsets == sorted(phase_offsets)

    for forbidden in (
        "V1_CUTOVER_PROGRESS_LEDGER_BEGIN",
        "V1_CUTOVER_PROGRESS_EVENTS_BEGIN",
        "start-ledger commit",
        "close-ledger commit",
        "integration progress steward",
        "### U-",
        "### S5：",
        "迁移 22 个产品策略",
        "五个固定代码阶段",
    ):
        assert forbidden not in plan

    assert len(plan.splitlines()) <= 350


def test_cutover_plan_scope_matches_the_current_publication_manifest() -> None:
    plan = _read_plan()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    names = tuple(entry["name"] for entry in manifest["entries"])

    assert len(names) == 7
    assert len(set(names)) == len(names)
    for name in names:
        assert f"`{name}`" in plan

    for source in (
        "strategy_library/generated/codex_chase_dd_control_breakout.py",
        "strategy_library/generated/codex_chase_momentum_breakout.py",
        "strategy_library/builtin/codex_focus_medium_frontier_ge2.py",
        "strategy_library/generated/codex_fresh_accel_chase_breakout.py",
    ):
        assert f"`{source}`" in plan

    assert "另外 15 个 `web/strategy_library/` 目录不是本轮产品范围" in plan
