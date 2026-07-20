from __future__ import annotations

import json

import tools.paper_codex_conformance as paper_codex_conformance
from tools.paper_codex_conformance import aggregate, build_prompt, evaluate_code


def test_control_plane_prompt_adds_causal_contract() -> None:
    task = {"id": "t01", "request": "构造趋势策略。"}

    minimal = build_prompt(task, condition="minimal_interface")
    controlled = build_prompt(task, condition="control_plane_contract")

    assert "negative shift" not in minimal
    assert "negative shift" in controlled
    assert "finalize_signals" in controlled


def test_evaluate_code_distinguishes_syntax_from_domain_conformance() -> None:
    future_leak = '''
def trade_function(df):
    df = df.copy()
    df["score"] = df["close"].shift(-1)
    return df
'''

    result = evaluate_code(future_leak)

    assert result["syntax_ok"] is True
    assert result["static_contract_ok"] is False
    assert result["full_conformance"] is False
    assert "future_data_shift" in result["issue_codes"]


def test_aggregate_separates_conditions() -> None:
    results = [
        {
            "condition": "minimal_interface",
            "returncode": 0,
            "elapsed_sec": 2.0,
            "evaluation": {"syntax_ok": True, "static_contract_ok": False, "security_ok": True, "full_conformance": False},
        },
        {
            "condition": "control_plane_contract",
            "returncode": 0,
            "elapsed_sec": 3.0,
            "evaluation": {"syntax_ok": True, "static_contract_ok": True, "security_ok": True, "full_conformance": True},
        },
    ]

    summary = aggregate(results)

    assert summary["by_condition"]["minimal_interface"]["full_conformance_count"] == 0
    assert summary["by_condition"]["control_plane_contract"]["full_conformance_count"] == 1


def test_run_one_retries_nonzero_cached_result(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / "runs"
    run_dir = output_root / "minimal_interface" / "t01" / "r01"
    run_dir.mkdir(parents=True)
    (run_dir / "result.json").write_text(
        json.dumps({"returncode": 124, "response": {"code": "stale"}}),
        encoding="utf-8",
    )
    (run_dir / "last_message.json").write_text(json.dumps({"code": "stale"}), encoding="utf-8")
    (run_dir / "events.jsonl").write_text("stale events", encoding="utf-8")
    (run_dir / "stderr.txt").write_text("stale error", encoding="utf-8")
    captured = {}

    def fake_command(*, schema, workspace, last_message, model):
        captured["last_message"] = last_message
        return ["codex", "-"]

    def fake_run(command, *, prompt, timeout_sec):
        captured["called"] = True
        captured["last_message"].write_text(
            json.dumps({"strategy_name": "fresh", "hypothesis": "fresh", "code": "def trade_function(df):\n    return df.copy()\n"}),
            encoding="utf-8",
        )
        return 0, "fresh events", "", False

    monkeypatch.setattr(paper_codex_conformance, "_codex_command", fake_command)
    monkeypatch.setattr(paper_codex_conformance, "_run_codex", fake_run)
    monkeypatch.setattr(paper_codex_conformance, "_codex_version", lambda: "codex-cli test")

    result = paper_codex_conformance.run_one(
        task={"id": "t01", "category": "trend", "request": "trend"},
        condition="minimal_interface",
        replicate=1,
        output_root=output_root,
        schema=tmp_path / "schema.json",
        model="test-model",
        force=False,
        timeout_sec=10,
    )

    assert captured["called"] is True
    assert result["returncode"] == 0
    assert result["response"]["strategy_name"] == "fresh"
    assert (run_dir / "events.jsonl").read_text(encoding="utf-8") == "fresh events"
    assert (run_dir / "stderr.txt").read_text(encoding="utf-8") == ""
