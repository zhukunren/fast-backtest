from __future__ import annotations

from pathlib import Path

import pytest

from strategy_lab.candidates import open_candidates
from strategy_lab.checks import check_program
from strategy_lab.cli import fixture, scaffold
from strategy_lab.engine import EngineSession, load_profile
from strategy_lab.generation import generate
from strategy_lab.validity import validity_status


@pytest.mark.parametrize("leaks_future", [False, True])
def test_full_window_score_detected_before_account_and_observation_export(tmp_path, leaks_future):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    if leaks_future:
        code = source.read_text(encoding="utf-8").replace(
            '"score": returns.copy()', '"score": returns + np.mean(close)'
        )
        source.write_text(code, encoding="utf-8")
    profile = Path(fixture(tmp_path / "data")["profile"])
    assert check_program(source, profile=profile)["ok"]
    batch = tmp_path / "batch"
    generate(source, batch, count=1)
    catalog = open_candidates(batch)
    with catalog.snapshot() as db:
        record = next(catalog.records(db))
    run = tmp_path / "run"
    cfg, _ = load_profile(profile, output_root=run / "runtime")
    session = EngineSession(
        cfg,
        catalog.program,
        run,
        feature_cache_bytes=0,
        raw_cache_bytes=1,
        use_raw_cache=False,
        export_observations=True,
    )
    try:
        result = session.execute(
            {"candidate_id": record.candidate_id, "parameters": record.payload}, include_result=True
        )
    finally:
        session.close()
    if leaks_future:
        assert result["status"] == "invalid"
        assert validity_status(result, record.candidate_id) == "failed"
        assert result["validity"]["column"] == "score"
        assert result["metrics"] is None and "_run_result" not in result
        assert not (run / "observations.sqlite").exists()
    else:
        assert result["status"] in {"completed", "no_signal"}
        assert validity_status(result, record.candidate_id) == "passed"
        assert len(result["validity"]["prefixes"]) == 2
        assert (run / "observations.sqlite").is_file()
