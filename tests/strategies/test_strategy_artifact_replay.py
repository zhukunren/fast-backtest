import json
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.external_evidence


def test_saved_source_replays_after_store_reload_without_sdk_or_trusted_install(pytestconfig, monkeypatch, tmp_path):
    from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment
    from web.domains.codex import service as codex_service
    from web.domains.codex.requests.contract import normalize_request, validate_candidate
    from web.domains.codex.requests.identity import OPERATOR
    from web.domains.codex.sessions.saved_strategies import start_saved_strategy_run
    from web.strategies import artifact_store as strategy_artifact_store

    image = pytestconfig.getoption("--strategy-sandbox-image")
    if not image:
        pytest.skip("requires real immutable sandbox image")
    monkeypatch.setenv("WEB_CODEX_SANDBOX_IMAGE", image)
    monkeypatch.setenv("WEB_TASK_STATE_DB", str(tmp_path / "tasks.sqlite3"))
    monkeypatch.setenv("WEB_BACKTEST_WORKER_RESERVE_MB", "512")
    monkeypatch.setenv("WEB_BACKTEST_PARENT_RESERVE_MB", "512")
    monkeypatch.setattr(strategy_artifact_store, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(codex_service.runs, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(codex_service.runs, "temporary_workspace_dir", lambda kind, task: tmp_path / "drafts" / task)
    source = (Path(__file__).resolve().parents[2] / "strategy_library/builtin/offline_smoke.py").read_text(
        encoding="utf-8"
    )
    request = normalize_request(
        {
            "requirement": "Replay engineering fixture",
            "start_date": "20250102",
            "end_date": "20250331",
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "min_return": 0,
        }
    )
    explanation = {
        "summary": "Fixture",
        "groups": [{"title": "Rule", "items": [{"title": "Intent", "description": "Fixture"}]}],
    }
    description = {
        "profile": dict.fromkeys(
            ("title", "summary", "buy_logic", "sell_logic", "position_text", "style_label"), "Fixture"
        ),
        "runtime": {},
        "buy": ["first bar"],
        "sell": ["sixth bar"],
        "indicators": [{"name": "score", "formula": "1"}],
        "investor_explanation": {"buy": explanation, "sell": explanation},
    }
    source, description = validate_candidate({"source": source, "description": json.dumps(description)}, request)
    saved = strategy_artifact_store.save_user_strategy(
        OPERATOR,
        task_id="prior-qualified-task",
        source=source.encode(),
        request=request,
        description=description,
        feedback={"qualified": True},
    )
    # Reload from disk by public ID; no old descriptor or SDK session survives.
    assert (
        strategy_artifact_store.load_strategy_revision(OPERATOR, saved["strategy_id"])["revision"] == saved["revision"]
    )
    sample = tmp_path / "sample"
    materialize_offline_smoke_data(sample)
    with offline_smoke_environment(sample):
        result = start_saved_strategy_run(
            saved["strategy_id"], principal=OPERATOR, execute_run=codex_service.execute_run
        )
        deadline = time.monotonic() + 90
        while result.get("running") and time.monotonic() < deadline:
            time.sleep(0.1)
            result = codex_service.get_run(result["task_id"])
    assert result["status"] == "qualified", (result.get("error"), result.get("results"))
    assert result["strategy_revision"] == saved["revision"]
    assert result["execution_backend"] == "isolated_preview"
    assert not result.get("isolation_cleanup_pending")
    assert result["source_hash"] == saved["source_sha256"]
