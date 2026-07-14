from __future__ import annotations

import json

import pytest

from integrations.agent_runtime import cli as agent_cli
from integrations.agent_runtime import mcp_server as agent_mcp

pytestmark = pytest.mark.unit

def test_cli_compare_runs_prints_json(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_cli,
        "compare_runs",
        lambda baseline, candidate, runs_root=None: {
            "ok": True,
            "status": "compared",
            "baseline_run_id": baseline,
            "candidate_run_id": candidate,
            "runs_root": runs_root,
        },
    )

    rc = agent_cli.main(
        [
            "compare-runs",
            "--run-id",
            "run-001",
            "--run-id",
            "run-002",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["status"] == "compared"
    assert payload["baseline_run_id"] == "run-001"
    assert payload["candidate_run_id"] == "run-002"


def test_cli_promote_prints_json(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_cli,
        "promote_candidate",
        lambda module, run_ref=None, runs_root=None, target="validated", evidence=None, evidence_refs=None, required_evidence=None, auto_discover_evidence=True, approved=False, execute=False, overwrite=False: {
            "ok": True,
            "module": module,
            "run_ref": run_ref,
            "target": target,
            "evidence": evidence or {},
            "evidence_refs": evidence_refs or {},
            "required_evidence": required_evidence or [],
            "auto_discover_evidence": auto_discover_evidence,
            "approved": approved,
            "execute": execute,
            "overwrite": overwrite,
        },
    )

    rc = agent_cli.main(
        [
            "promote",
            "--module",
            "strategy_library.generated.agent_demo_alpha",
            "--run-ref",
            "run-001",
            "--evidence",
            "smoke=pass",
            "--evidence-ref",
            "regression=file:output/regression.json",
            "--require-evidence",
            "regression",
            "--no-auto-evidence",
            "--approved",
            "--execute",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["module"] == "strategy_library.generated.agent_demo_alpha"
    assert payload["run_ref"] == "run-001"
    assert payload["evidence"]["smoke"] == "pass"
    assert payload["evidence_refs"]["regression"] == "file:output/regression.json"
    assert payload["required_evidence"] == ["regression"]
    assert payload["auto_discover_evidence"] is False
    assert payload["approved"] is True
    assert payload["execute"] is True


def test_mcp_tool_catalog_includes_compare_runs() -> None:
    response = agent_mcp.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/list",
            "params": {},
        }
    )

    assert response["result"]["tools"]
    tool_names = [tool["name"] for tool in response["result"]["tools"]]
    assert "health" in tool_names
    assert "compare_runs" in tool_names
    assert "promote_candidate" in tool_names


def test_mcp_handle_request_wraps_tool_result(monkeypatch) -> None:
    monkeypatch.setattr(
        agent_mcp,
        "dispatch_tool_call",
        lambda tool_name, arguments=None: {
            "ok": True,
            "tool_name": tool_name,
            "arguments": arguments or {},
        },
    )

    response = agent_mcp.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "health",
                "arguments": {},
            },
        }
    )

    assert response["result"]["isError"] is False
    assert response["result"]["structuredContent"]["tool_name"] == "health"
    assert response["result"]["content"][0]["type"] == "text"


def test_mcp_call_tool_prints_json(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        agent_mcp,
        "dispatch_tool_call",
        lambda tool_name, arguments=None: {
            "ok": True,
            "tool_name": tool_name,
            "arguments": arguments or {},
        },
    )

    rc = agent_mcp.main(["call-tool", "--tool", "health", "--arguments", "{}"])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["tool_name"] == "health"


def test_mcp_dispatch_compare_runs_delegates(monkeypatch) -> None:
    monkeypatch.setattr(
        agent_mcp,
        "compare_runs",
        lambda baseline_run_ref, candidate_run_ref, runs_root=None: {
            "ok": True,
            "baseline_run_ref": baseline_run_ref,
            "candidate_run_ref": candidate_run_ref,
            "runs_root": runs_root,
        },
    )

    payload = agent_mcp.dispatch_tool_call(
        "compare_runs",
        {
            "baseline_run_ref": "run-a",
            "candidate_run_ref": "run-b",
            "runs_root": "tmp_runs",
        },
    )

    assert payload["ok"] is True
    assert payload["baseline_run_ref"] == "run-a"
    assert payload["candidate_run_ref"] == "run-b"


def test_mcp_dispatch_promote_candidate_delegates(monkeypatch) -> None:
    monkeypatch.setattr(
        agent_mcp,
        "promote_candidate",
        lambda module, run_ref=None, runs_root=None, target="validated", evidence=None, evidence_refs=None, required_evidence=None, auto_discover_evidence=True, approved=False, execute=False, overwrite=False: {
            "ok": True,
            "module": module,
            "run_ref": run_ref,
            "runs_root": runs_root,
            "target": target,
            "evidence": evidence or {},
            "evidence_refs": evidence_refs or {},
            "required_evidence": required_evidence or [],
            "auto_discover_evidence": auto_discover_evidence,
            "approved": approved,
            "execute": execute,
            "overwrite": overwrite,
        },
    )

    payload = agent_mcp.dispatch_tool_call(
        "promote_candidate",
        {
            "module": "strategy_library.generated.agent_demo_alpha",
            "run_ref": "run-001",
            "runs_root": "tmp_runs",
            "target": "validated",
            "evidence": {"smoke": "pass"},
            "evidence_refs": {"regression": "file:output/regression.json"},
            "required_evidence": ["topn_slice"],
            "auto_discover_evidence": False,
            "approved": True,
            "execute": True,
        },
    )

    assert payload["ok"] is True
    assert payload["module"] == "strategy_library.generated.agent_demo_alpha"
    assert payload["run_ref"] == "run-001"
    assert payload["runs_root"] == "tmp_runs"
    assert payload["evidence"]["smoke"] == "pass"
    assert payload["evidence_refs"]["regression"] == "file:output/regression.json"
    assert payload["required_evidence"] == ["topn_slice"]
    assert payload["auto_discover_evidence"] is False
    assert payload["approved"] is True
    assert payload["execute"] is True
