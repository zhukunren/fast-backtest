from __future__ import annotations

import ast
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from app.offline_smoke_service import build_offline_smoke_panel
from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

from strategy_lab.cli import fixture, scaffold
from strategy_lab.engine import EngineSession, load_profile
from strategy_lab.generation import generate, read_batch
from strategy_lab.ledger import RunLedger


def _author_capability_fixture(source: Path, case: str) -> None:
    scaffold("panel" if case == "panel" else "cross_section", source)
    tree = ast.parse(source.read_text(encoding="utf-8"))
    strategy = next(node for node in tree.body if isinstance(node, ast.ClassDef))
    assignment = next(node for node in strategy.body if isinstance(node, ast.Assign))
    meta = ast.literal_eval(assignment.value)
    if case == "reverse_rank":
        meta["cross_section_specs"][0]["ascending"] = False
    if case == "transforms":
        meta["cross_section_specs"].extend(
            [
                {"method": "mean", "source_col": "batch_momentum", "output_col": "market_mean"},
                {"method": "zscore", "source_col": "batch_momentum", "output_col": "standardized"},
                {
                    "method": "neutralize",
                    "source_col": "batch_momentum",
                    "output_col": "residual",
                    "exposure_cols": ["volume"],
                    "min_samples": 3,
                    "rank_deficiency": "allow",
                    "sample": {"finite_only": True},
                },
            ]
        )
        signal = next(
            node for node in strategy.body if isinstance(node, ast.FunctionDef) and node.name == "compute_signals"
        )
        signal.body = ast.parse("""
percentile = panel.column("batch_momentum_pct")
momentum = panel.column("batch_momentum")
market = panel.column("market_mean")
standardized = panel.column("standardized")
residual = panel.column("residual")
valid = np.isfinite(percentile) & np.isfinite(standardized) & np.isfinite(residual)
return SignalBatch(
    buy_raw=valid & (percentile >= self.parameters["entry_percentile"]) & (momentum >= market),
    sell_raw=valid & ((percentile <= self.parameters["exit_percentile"]) | (momentum < market)),
    columns={"score": (percentile + standardized * 0.01 + residual).copy()},
)
""").body
    if case == "custom_cross_section":
        meta["feature_scope"] = "cross_section"
        feature = next(
            node for node in strategy.body if isinstance(node, ast.FunctionDef) and node.name == "build_features"
        )
        feature.body = ast.parse("""
momentum = stock_pct_change(panel.column("close"), panel.stock_id_by_row, periods=feature_parameters["lookback"])
relative = np.full(panel.row_count, np.nan)
eligible = panel.universe_eligible
for date_id in np.unique(panel.date_id_by_row):
    rows = panel.date_rows(int(date_id))
    sample = rows[np.isfinite(momentum[rows])]
    if eligible is not None:
        sample = sample[eligible[sample]]
    if len(sample):
        relative[sample] = momentum[sample] - np.mean(momentum[sample])
return FeatureBatch(columns={"batch_momentum": momentum, "custom_relative": relative})
""").body
        signal = next(
            node for node in strategy.body if isinstance(node, ast.FunctionDef) and node.name == "compute_signals"
        )
        signal.body = ast.parse("""
percentile = panel.column("batch_momentum_pct")
relative = panel.column("custom_relative")
valid = np.isfinite(percentile) & np.isfinite(relative)
return SignalBatch(
    buy_raw=valid & (percentile >= self.parameters["entry_percentile"]) & (relative >= 0.0),
    sell_raw=valid & ((percentile <= self.parameters["exit_percentile"]) | (relative < 0.0)),
    columns={"score": (percentile + relative).copy()},
)
""").body
    assignment.value = ast.parse(repr(meta), mode="eval").body
    source.write_text(ast.unparse(ast.fix_missing_locations(tree)), encoding="utf-8")


def _full_cross_section_fixture(root: Path) -> Path:
    profile = Path(fixture(root)["profile"])
    original = pd.read_csv(root / "prices" / "300001.SZ.csv", dtype={"stock_code": str})
    codes = ["300001.SZ"]
    for index in range(1, 4):
        frame = original.copy()
        code = f"30000{index + 1}.SZ"
        codes.append(code)
        frame["stock_code"] = code
        scale = 1 + index * 0.1 + np.arange(len(frame)) * 0.0005 * (index + 1)
        for column in ("open", "high", "low", "close"):
            frame[column] *= scale
        frame["volume"] *= 1 + index * 0.4
        frame.to_csv(root / "prices" / f"{code}.csv", index=False)
    pd.DataFrame({"stock_code": codes, "stock_name": ["FIXTURE"] * len(codes)}).to_csv(
        root / "stock_basic.csv", index=False
    )
    build_offline_smoke_panel(root, root / "panel.parquet")
    return profile


@pytest.mark.parametrize("engine", ["legacy", "slot", "slot_broker", "broker"])
@pytest.mark.parametrize("template", ["panel", "cross_section", "reverse_rank", "transforms", "custom_cross_section"])
def test_cached_batch_matches_uncached_full_framework_execution(tmp_path, template, engine):
    source = tmp_path / "source.py"
    _author_capability_fixture(source, template)
    fixture_root = tmp_path / "fixture"
    profile = _full_cross_section_fixture(fixture_root)
    profile_values = json.loads(profile.read_text(encoding="utf-8"))
    profile_values["config_overrides"]["portfolio.engine"] = engine
    profile.write_text(json.dumps(profile_values), encoding="utf-8")
    batch = tmp_path / "batch"
    generate(source, batch, count=8, seed=42)
    _, program = read_batch(batch)
    with sqlite3.connect(batch / "candidates.sqlite") as connection:
        rows = list(
            connection.execute("SELECT candidate_id,parameters_json FROM candidates ORDER BY feature_group,seq LIMIT 2")
        )
    candidates = [{"candidate_id": key, "parameters": json.loads(parameters)} for key, parameters in rows]
    assert candidates[0]["parameters"]["lookback"] == candidates[1]["parameters"]["lookback"]
    cfg, _ = load_profile(profile, output_root=tmp_path / "runtime")
    cached = EngineSession(cfg, program, tmp_path / "cached", feature_cache_bytes=1024**2, raw_cache_bytes=1024**2)
    reference = EngineSession(
        cfg, program, tmp_path / "reference", feature_cache_bytes=0, raw_cache_bytes=1024**2, use_raw_cache=False
    )
    try:
        for candidate in candidates:
            actual = cached.execute(candidate, include_result=True)
            expected = reference.execute(candidate, include_result=True)
            assert actual["status"] == expected["status"] == "completed"
            assert actual["metrics"] == expected["metrics"]
            pd.testing.assert_frame_equal(
                actual["_run_result"].payload.equity_curve,
                expected["_run_result"].payload.equity_curve,
                check_exact=True,
            )
            for field in ("selected_df", "candidate_df", "daily_summary_df"):
                left = getattr(actual["_run_result"].payload.decision_artifacts, field)
                right = getattr(expected["_run_result"].payload.decision_artifacts, field)
                if left is not None or right is not None:
                    pd.testing.assert_frame_equal(left, right, check_exact=True)
            assert (
                financial_digest_from_result(actual["_run_result"])[0]
                == financial_digest_from_result(expected["_run_result"])[0]
            )
            assert actual["strategy_evidence"]["source_owner"] == program.source_sha256
            assert actual["strategy_evidence"]["formula_shape_id"] == program.formula_shape_id
            if template != "panel":
                assert "batch_panel_cross_section" in actual["timings_sec"]
                assert "rank" in actual["strategy_evidence"]["cross_section_methods"]
            if template == "transforms":
                assert set(actual["strategy_evidence"]["cross_section_methods"]) == {
                    "rank",
                    "mean",
                    "zscore",
                    "neutralize",
                }
            if template == "custom_cross_section":
                assert actual["strategy_evidence"]["feature_scope"] == "cross_section"
        assert cached.features.stats()["misses"] == 1
        assert cached.features.stats()["hits"] == 1
        assert cached.raw.stats()["hits"] == 1
    finally:
        cached.close()
        reference.close()


def test_market_change_is_rejected_before_a_candidate_executes(tmp_path):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    data = tmp_path / "fixture"
    profile = Path(fixture(data)["profile"])
    batch = tmp_path / "batch"
    generate(source, batch, count=1)
    _, program = read_batch(batch)
    cfg, _ = load_profile(profile, output_root=tmp_path / "runtime")
    session = EngineSession(cfg, program, tmp_path / "cached", feature_cache_bytes=1024, raw_cache_bytes=1024)
    try:
        catalog = data / "stock_basic.csv"
        catalog.write_bytes(catalog.read_bytes() + b"\n")
        with pytest.raises(ValueError, match="market input changed"):
            session.check_inputs()
    finally:
        session.close()


def test_ledger_recovers_unfinished_tasks_and_rejects_rebinding(tmp_path):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=4)
    run = tmp_path / "run"
    ledger = RunLedger(run, identity={"data": "one"}, candidates=batch / "candidates.sqlite", expected_count=4)
    task = ledger.claim()
    ledger.complete(task, {"candidate_id": task["candidate_id"], "status": "completed"})
    unfinished = ledger.claim()
    ledger.close()
    resumed = RunLedger(
        run, identity={"data": "one"}, candidates=batch / "candidates.sqlite", expected_count=4, resume=True
    )
    assert resumed.counts == {"done": 1, "failed": 0, "pending": 3, "running": 0}
    recovered = resumed.claim()
    assert recovered["task_id"] == unfinished["task_id"]
    resumed.close()
    with pytest.raises(ValueError, match="identity changed"):
        RunLedger(run, identity={"data": "two"}, candidates=batch / "candidates.sqlite", expected_count=4, resume=True)


def test_retry_keeps_previous_failure_evidence(tmp_path):
    source = tmp_path / "source.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=1)
    ledger = RunLedger(
        tmp_path / "run", identity={"data": "one"}, candidates=batch / "candidates.sqlite", expected_count=1
    )
    try:
        first = ledger.claim()
        ledger.complete(first, {"candidate_id": first["candidate_id"], "status": "timeout", "error": "timed out"})
        ledger.retry_failed()
        second = ledger.claim()
        ledger.complete(second, {"candidate_id": second["candidate_id"], "status": "completed"})
        attempts = list(ledger.connection.execute("SELECT attempt,result_json FROM task_attempts ORDER BY attempt"))
        assert [row[0] for row in attempts] == [1, 2]
        assert json.loads(attempts[0][1])["error"] == "timed out"
        assert ledger.counts["done"] == 1 and ledger.counts["failed"] == 0
    finally:
        ledger.close()
