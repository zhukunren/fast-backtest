from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


pytestmark = pytest.mark.unit


DOC_CONTRACTS = {
    ROOT / "docs" / "README.md": {
        "active_entrypoints": "`docs/ACTIVE_ENTRYPOINTS.md`",
        "active_plan": "`docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md`",
        "current_architecture": "`docs/architecture/CURRENT_ARCHITECTURE.md`",
        "slim_boundary": "`docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md`",
        "curated_runner": "`tools/run_curated_regression.py`",
        "archive_index": "`docs/archive/README.md`",
        "quick_regression_heading": "当前固定快速回归入口建议分三组维护：",
    },
    ROOT / "docs" / "architecture" / "README.md": {
        "active_plan": "`docs/architecture/MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md`",
        "current_architecture": "`docs/architecture/CURRENT_ARCHITECTURE.md`",
        "slim_boundary": "`docs/architecture/REPOSITORY_SLIM_BOUNDARY_2026-05-26.md`",
        "curated_runner": "`tools/run_curated_regression.py`",
        "archive_index": "`docs/archive/README.md`",
        "quick_regression_heading": "固定快速回归清单建议分三组执行：",
    },
    ROOT / "docs" / "architecture" / "MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md": {
        "curated_runner": "`tools/run_curated_regression.py`",
        "quick_regression_heading": "当前固定快速回归入口建议分三组维护：",
    },
}


def _extract_powershell_block(path: Path, heading: str) -> str:
    text = path.read_text(encoding="utf-8")
    heading_index = text.index(heading)
    block_start = text.index("```powershell", heading_index)
    block_end = text.index("```", block_start + len("```powershell"))
    return text[block_start:block_end + 3].strip()


def test_docs_indexes_keep_current_source_of_truth_links() -> None:
    for path, contract in DOC_CONTRACTS.items():
        text = path.read_text(encoding="utf-8")
        active_plan = contract.get("active_plan")
        current_architecture = contract.get("current_architecture")
        curated_runner = contract.get("curated_runner")
        archive_index = contract.get("archive_index")
        active_entrypoints = contract.get("active_entrypoints")
        slim_boundary = contract.get("slim_boundary")
        if active_entrypoints is not None:
            assert active_entrypoints in text, f"{path.relative_to(ROOT)} should point to ACTIVE_ENTRYPOINTS.md"
        if active_plan is not None:
            assert active_plan in text, f"{path.relative_to(ROOT)} should point to the active maintainability plan"
        if current_architecture is not None:
            assert current_architecture in text, f"{path.relative_to(ROOT)} should point to CURRENT_ARCHITECTURE.md"
        if slim_boundary is not None:
            assert slim_boundary in text, f"{path.relative_to(ROOT)} should point to the repository slim boundary"
        if curated_runner is not None:
            assert curated_runner in text, f"{path.relative_to(ROOT)} should mention the curated regression runner"
        if archive_index is not None:
            assert archive_index in text, f"{path.relative_to(ROOT)} should point to the archive index"


def test_quick_regression_blocks_stay_in_sync_across_docs() -> None:
    expected_block: str | None = None
    for path in (
        ROOT / "docs" / "README.md",
        ROOT / "docs" / "architecture" / "README.md",
        ROOT / "docs" / "architecture" / "MAINTAINABILITY_KEEP_DEFER_EXECUTION_PLAN_2026-04-03.md",
    ):
        heading = DOC_CONTRACTS[path]["quick_regression_heading"]
        block = _extract_powershell_block(path, heading)
        if expected_block is None:
            expected_block = block
            continue
        assert block == expected_block, f"{path.relative_to(ROOT)} quick regression block drifted from the canonical list"


def test_claude_md_tracks_current_strategy_and_result_paths() -> None:
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

    assert "strategies/qualified/" not in text
    assert "qualified/" not in text
    assert "backtest/portfolio_stage.py" not in text
    assert "backtest/run_result.py" not in text
    assert "strategies/validated/" in text
    assert "results.py" in text


def test_agent_docs_index_and_rule_stay_wired() -> None:
    docs_index = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
    agent_index = (ROOT / "docs" / "agent" / "README.md").read_text(encoding="utf-8")
    cli_contract = (ROOT / "docs" / "agent" / "CLI_CONTRACT.md").read_text(encoding="utf-8")
    mcp_contract = (ROOT / "docs" / "agent" / "MCP_CONTRACT.md").read_text(encoding="utf-8")
    pydantic_doc = (ROOT / "docs" / "validation" / "pydantic.md").read_text(encoding="utf-8")
    runbook = (ROOT / "docs" / "agent" / "RUNBOOK.md").read_text(encoding="utf-8")
    boundaries = (
        ROOT / "docs" / "agent" / "STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md"
    ).read_text(encoding="utf-8")
    dry_run = (ROOT / "docs" / "agent" / "archive" / "DRY_RUN_2026-04-22.md").read_text(encoding="utf-8")
    roadmap = (ROOT / "docs" / "ai" / "CODEX_NATIVE_ROADMAP_2026-04-22.md").read_text(
        encoding="utf-8"
    )
    runtime_readme = (ROOT / "integrations" / "agent_runtime" / "README.md").read_text(
        encoding="utf-8"
    )

    assert "`docs/agent/README.md`" in docs_index
    assert "`docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md`" in docs_index
    assert "`docs/agent/RUNBOOK.md`" in docs_index
    assert "`docs/agent/CLI_CONTRACT.md`" in docs_index
    assert "`docs/agent/MCP_CONTRACT.md`" in docs_index
    assert "`docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`" in docs_index
    assert "`docs/agent/archive/DRY_RUN_2026-04-22.md`" in docs_index
    assert "`docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md`" in docs_index
    assert "`integrations/agent_runtime/README.md`" in docs_index
    assert "`docs/ai/CODEX_NATIVE_ROADMAP_2026-04-22.md`" in agent_index
    assert "`docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md`" in agent_index
    assert "`docs/agent/RUNBOOK.md`" in agent_index
    assert "`docs/agent/CLI_CONTRACT.md`" in agent_index
    assert "`docs/agent/MCP_CONTRACT.md`" in agent_index
    assert "`docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`" in agent_index
    assert "`docs/agent/archive/DRY_RUN_2026-04-22.md`" in agent_index
    assert "`docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md`" in agent_index
    assert "`integrations/agent_runtime/README.md`" in agent_index
    assert "`docs/agent/CHANGE_WORKFLOW_RULE_2026-04-22.md`" in roadmap
    assert "`docs/agent/STAGE_FREEZE_DECISION_2026-04-23.md`" in roadmap
    assert "`docs/agent/RUNBOOK.md`" in roadmap
    assert "`compare-runs`" in cli_contract
    assert "`promote`" in cli_contract
    assert "`topn_slice`" in cli_contract or "topn_slice" in cli_contract
    assert "`regression`" in cli_contract or "regression" in cli_contract
    assert "`evidence-ref`" in cli_contract or "evidence-ref" in cli_contract
    assert "`validation_precheck_failed`" in cli_contract or "validation_precheck_failed" in cli_contract
    assert "`backtest_precheck_failed`" in cli_contract or "backtest_precheck_failed" in cli_contract
    assert "`module_not_found`" in cli_contract or "module_not_found" in cli_contract
    assert "`invalid_date_window`" in cli_contract or "invalid_date_window" in cli_contract
    assert "`initialize`" in mcp_contract
    assert "`tools/list`" in mcp_contract
    assert "`tools/call`" in mcp_contract
    assert "`promote_candidate`" in mcp_contract
    assert "`required_evidence`" in mcp_contract or "required_evidence" in mcp_contract
    assert "`evidence_refs`" in mcp_contract or "evidence_refs" in mcp_contract
    assert "`validation_precheck_failed`" in mcp_contract or "validation_precheck_failed" in mcp_contract
    assert "`backtest_precheck_failed`" in mcp_contract or "backtest_precheck_failed" in mcp_contract
    assert "`docs/agent/STRATEGY_PROMOTION_BOUNDARIES_2026-04-22.md`" in runbook
    assert "`strategies/generated/`" in boundaries
    assert "`strategies/validated/`" in boundaries
    assert "`strategies/builtin/`" in boundaries
    assert "`integrations.agent_runtime.cli health`" in dry_run or "python -m integrations.agent_runtime.cli health" in dry_run
    assert "`integrations.agent_runtime.cli preflight`" in dry_run or "python -m integrations.agent_runtime.cli preflight" in dry_run
    assert "`integrations.agent_runtime.cli offline-smoke`" in dry_run or "python -m integrations.agent_runtime.cli offline-smoke" in dry_run
    assert "`integrations.agent_runtime.cli preflight`" in runbook or "python -m integrations.agent_runtime.cli preflight" in runbook
    assert "`integrations.agent_runtime.cli offline-smoke`" in runbook or "python -m integrations.agent_runtime.cli offline-smoke" in runbook
    assert "`integrations.agent_runtime.cli compare-runs`" in runbook or "python -m integrations.agent_runtime.cli compare-runs" in runbook
    assert "`integrations.agent_runtime.cli promote`" in runbook or "python -m integrations.agent_runtime.cli promote" in runbook
    assert "`evidence-ref`" in runbook or "evidence-ref" in runbook
    assert "`integrations.agent_runtime.mcp_server`" in runbook or "python -m integrations.agent_runtime.mcp_server" in runbook
    assert "`integrations/agent_runtime/README.md`" in runbook
    assert "`integrations/openclaw/README.md`" in runtime_readme
    assert "`preflight`" in runtime_readme
    assert "`offline-smoke`" in runtime_readme
    assert "`compare-runs`" in runtime_readme
    assert "`promote`" in runtime_readme
    assert "`mcp_server.py`" in runtime_readme
    assert "validation_precheck_failed" in pydantic_doc
    assert "backtest_precheck_failed" in pydantic_doc
