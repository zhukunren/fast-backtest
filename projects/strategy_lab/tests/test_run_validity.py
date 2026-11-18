from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import MappingProxyType
from weakref import ref

import numpy as np
import pandas as pd
import pytest
from backtest.orchestration.mode_runners import StageTimer
from core.panel_storage import PricePanel

from strategy_lab.candidates import open_candidates
from strategy_lab.checks import check_program
from strategy_lab.cli import fixture, scaffold
from strategy_lab.engine import EngineSession, load_profile
from strategy_lab.generation import generate
from strategy_lab.validity import PrefixIndexCache, validity_status


def test_prefix_index_budget_and_ownership_follow_sealed_row_space():
    panel = PricePanel.from_frame(
        pd.DataFrame(
            {
                "stock_code": ["300001.SZ"] * 3 + ["300002.SZ"] * 2,
                "trade_date": pd.to_datetime(["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-03", "2025-01-06"]),
            }
        )
    )
    timer = StageTimer(enabled=True)
    cache = PrefixIndexCache()
    first = cache.select(panel, 0, timer, budget_bytes=4096)
    second = cache.select(panel, 1, timer, budget_bytes=4096)
    assert cache.select(panel, 0, timer, budget_bytes=4096) is first
    assert first.rows.tolist() == [0] and second.rows.tolist() == [0, 1, 3]
    assert second.index.stock_codes == ("300001.SZ", "300002.SZ")
    assert not second.rows.flags.writeable and not second.index.next_row_by_row.flags.writeable
    assert cache.retained_bytes == first.retained_bytes + second.retained_bytes
    assert cache.select(panel, 0, timer, budget_bytes=1) is not first
    assert cache.retained_bytes == 0 and cache.admission_rejections == 1

    assert cache.select(panel, 0, timer, budget_bytes=4096) is not first
    original_dates = ref(panel.columns["trade_date"])
    mutable = panel.index.trade_dates.copy()
    view = mutable.view()
    view.setflags(write=False)
    other = replace(
        panel,
        index=replace(panel.index, trade_dates=view),
        columns=MappingProxyType({**panel.columns, "trade_date": view}),
    )
    uncached = cache.select(other, 0, timer, budget_bytes=4096)
    mutable += np.timedelta64(1, "D")
    changed = cache.select(other, 0, timer, budget_bytes=4096)
    assert changed.index.trade_dates[0] != uncached.index.trade_dates[0]
    assert cache.retained_bytes == 0 and cache.hits == 1
    cache.select(panel, 0, timer, budget_bytes=4096)
    del other, panel
    assert original_dates() is None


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
        raw_cache_bytes=2 * 1024**2,
        export_observations=True,
    )
    try:
        result = session.execute(
            {"candidate_id": record.candidate_id, "parameters": record.payload}, include_result=True
        )
        warm = session.execute({"candidate_id": record.candidate_id, "parameters": record.payload}, include_result=True)
    finally:
        session.close()
    assert warm["validity"] == result["validity"]
    assert warm["metrics"] == result["metrics"]
    assert warm["prefix_index_task_delta"]["hits"] == len(result["validity"]["prefixes"])
    assert "panel_prefix_index_build" in result["timings_sec"]
    assert "panel_prefix_index_build" not in warm["timings_sec"]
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
