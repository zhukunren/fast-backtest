"""Selection edge cases use explicit synthetic account-result oracles."""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from backtest.result import CurveMetrics, CurvePayload
from backtest.result.observations import iter_daily_net_returns

from strategy_lab.candidates import open_candidates
from strategy_lab.cli import scaffold
from strategy_lab.generation import generate
from strategy_lab.identity import file_sha256
from strategy_lab.ledger import RunLedger
from strategy_lab.observations import read_observations, save_observations
from strategy_lab.reporting import report_run
from strategy_lab.similarity import event_overlap, index_keys, read_selection, return_correlation, screen_run
from strategy_lab.validity import PREFIX_AUDIT


def curve(returns, *, dates=None, trades=5, events=None):
    dates = pd.bdate_range("2025-01-02", periods=len(returns)) if dates is None else dates
    equity = np.cumprod(1 + np.asarray(returns, dtype=float))
    execution = SimpleNamespace(
        fills_df=pd.DataFrame(events or [], columns=["trade_date", "stock_code", "side"]), risk_fills_df=pd.DataFrame()
    )
    return CurvePayload(
        engine_id="broker",
        decision_artifacts=None,
        equity_curve=pd.DataFrame({"trade_date": dates, "sum_net_value": equity}),
        metrics=CurveMetrics(float(equity[-1]) if np.isfinite(equity[-1]) else 1.0, 0.0, trades),
        execution=execution,
    )


def make_run(tmp_path, series, *, trades=None, dates=None, missing=(), failed=(), invalid=(), unchecked=()):
    source = tmp_path / "batch.py"
    scaffold("panel", source)
    batch = tmp_path / "batch"
    generate(source, batch, count=len(series), seed=7)
    catalog = open_candidates(batch)
    run = tmp_path / "run"
    ledger = RunLedger(
        run,
        identity={"source": catalog.program.source_sha256},
        candidates=batch / "candidates.sqlite",
        expected_count=len(series),
        catalog_source=catalog,
    )
    # Claim order follows feature groups, so assign oracle series by stable seq.
    ids = [row[0] for row in ledger.connection.execute("SELECT candidate_id FROM tasks ORDER BY seq")]
    index_by_id = {value: index for index, value in enumerate(ids)}
    while task := ledger.claim():
        index = index_by_id[task["candidate_id"]]
        result = {
            "candidate_id": task["candidate_id"],
            "status": "failed" if index in failed else "invalid" if index in invalid else "completed",
            "strategy_evidence": {"behavior_context": "explicit_synthetic_oracle"},
        }
        if index not in unchecked and index not in failed:
            result["validity"] = {
                "schema": PREFIX_AUDIT,
                "candidate_id": task["candidate_id"],
                "context": "explicit_synthetic_oracle",
                "status": "failed" if index in invalid else "passed",
                "prefixes": [{"through": "2025-01-02", "rows": 1}, {"through": "2025-01-03", "rows": 2}],
            }
        if index not in missing and index not in failed:
            actual_dates = dates[index] if dates else pd.bdate_range("2025-01-02", periods=len(series[index]))
            events = [
                (actual_dates[i], f"30000{i}.SZ", "buy")
                for i in range(min(trades[index] if trades else 5, len(actual_dates)))
            ]
            payload = curve(series[index], dates=actual_dates, trades=trades[index] if trades else 5, events=events)
            result["metrics"] = {"final_net_value": payload.metrics.final_net_value}
            result["observations"] = save_observations(
                run,
                payload,
                candidate_id=task["candidate_id"],
                task_id=task["task_id"],
                context="explicit_synthetic_oracle",
            )
        ledger.complete(task, result)
    ledger.close()
    return run, batch, ids


def test_invalid_and_unknown_results_cannot_rank_or_screen_other_candidates(tmp_path):
    values = np.tile([0.01, -0.005], 20)
    run, batch, ids = make_run(tmp_path, [values, values * 2, values * 3], invalid=(1,), unchecked=(2,))
    report = report_run(run, export_csv=tmp_path / "summary.csv")
    assert report["best_final_net_value"]["candidate_id"] == ids[0]
    assert report["validity_counts"] == {"failed": 1, "passed": 1, "unknown": 1}
    summary = pd.read_csv(tmp_path / "summary.csv").set_index("candidate_id")
    assert pd.isna(summary.loc[ids[1], "final_net_value"]) and pd.isna(summary.loc[ids[2], "final_net_value"])

    selection = screen_run(run, tmp_path / "selected", enabled=True)
    assert selection["stats"]["exact_comparisons"] == 0
    assert selection["stats"]["observed_exact_duplicates"] == 0
    with read_selection(tmp_path / "selected", open_candidates(batch))[0] as retained:
        assert set(retained) == {ids[0], ids[2]}
    selected_rows = {item[0]: item[3] for item in rows(tmp_path / "selected")}
    assert selected_rows[ids[1]]["screen_type"] == "invalid_result"
    assert selected_rows[ids[2]]["flags"] == ["validity_unknown"]


def rows(directory):
    with sqlite3.connect(directory / "selection.sqlite") as db:
        return [
            (candidate_id, bool(keep), representative, json.loads(details))
            for candidate_id, keep, representative, details in db.execute(
                "SELECT candidate_id,keep,representative_id,details_json FROM selection ORDER BY seq"
            )
        ]


def test_returns_use_net_daily_changes_preserve_zero_and_missing():
    payload = curve([0.0, 0.1, 0.0, -0.1])
    daily = [item for chunk in iter_daily_net_returns(payload, chunk_size=2) for item in chunk]
    np.testing.assert_allclose([item[1] for item in daily], [0, 0.1, 0, -0.1], atol=1e-15)
    payload.equity_curve.loc[1, "sum_net_value"] = np.nan
    missing = [item for chunk in iter_daily_net_returns(payload) for item in chunk]
    assert missing[1][1] is None and missing[2][1] is None
    assert return_correlation(missing, missing)[1] == "missing_returns"
    assert return_correlation(daily, list(reversed(daily)))[1] == "time_axis_mismatch"
    assert event_overlap([("2025-01-02", "A", "buy")], [("2025-01-03", "A", "buy")])[0] == 0
    assert event_overlap([("2025-01-02", "A", "buy")], [("2025-01-02", "A", "sell")])[0] == 0


def test_exact_duplicates_negative_zero_missing_low_trades_and_disabled(tmp_path):
    rng = np.random.default_rng(3)
    a = rng.normal(0, 0.01, 30)
    similar = a + rng.normal(0, 0.00001, 30)
    run, batch, ids = make_run(
        tmp_path,
        [a, a, similar, -a, np.zeros(30), a * 0.5, a * 0.7, a * 0.9],
        trades=[5, 5, 5, 5, 0, 0, 5, 5],
        missing=(6,),
        failed=(7,),
    )
    before = file_sha256(batch / "candidates.sqlite")
    disabled = screen_run(run, tmp_path / "disabled", min_samples=10)
    assert disabled["retained"] == 8 and disabled["excluded"] == 0
    actual = screen_run(run, tmp_path / "selected", enabled=True, min_samples=10)
    selected = rows(tmp_path / "selected")
    assert selected[0][1] and not selected[1][1] and not selected[2][1]
    assert selected[1][3]["screen_type"] == "observed_returns_equal"
    assert selected[3][1]  # Negative correlation is useful, not discarded by abs(corr).
    assert "zero_variance" in selected[4][3]["flags"]
    assert "low_trade_count" in selected[5][3]["flags"] and selected[5][1]
    assert "missing_account_evidence" in selected[6][3]["flags"] and selected[6][1]
    assert "not_executed_successfully" in selected[7][3]["flags"]
    assert actual["retained"] == 6 and not actual["all_retained_pairs_below_threshold"]
    assert file_sha256(batch / "candidates.sqlite") == before
    candidates, _ = read_selection(tmp_path / "selected", open_candidates(batch))
    assert ids[0] in candidates and ids[1] not in candidates


def test_similarity_is_not_transitive_and_selection_deterministic(tmp_path):
    rng = np.random.default_rng(5)
    vectors = rng.normal(size=(40, 2))
    vectors -= vectors.mean(axis=0)
    u, v = np.linalg.qr(vectors)[0].T
    a, b, c = u * 0.01, (u + v) * 0.01 / np.sqrt(2), v * 0.01
    run, batch, ids = make_run(tmp_path, [a, b, c])
    first = screen_run(run, tmp_path / "one", enabled=True, threshold=0.7)
    second = screen_run(run, tmp_path / "two", enabled=True, threshold=0.7)
    assert first["identity"] == second["identity"]
    selected = rows(tmp_path / "one")
    assert [row[1] for row in selected] == [True, False, True]
    assert selected[1][2] == ids[0] and selected[2][2] == ids[2]
    assert first["all_retained_pairs_below_threshold"]
    with sqlite3.connect(tmp_path / "one" / "selection.sqlite") as db:
        db.execute("UPDATE selection SET keep=1 WHERE seq=2")
    with pytest.raises(ValueError, match="digest"):
        read_selection(tmp_path / "one", open_candidates(batch))


def test_axis_mismatch_insufficient_samples_and_pair_budget_are_explicit(tmp_path):
    a = np.random.default_rng(1).normal(0, 0.01, 30)
    dates = [
        pd.bdate_range("2025-01-02", periods=30),
        pd.bdate_range("2025-01-03", periods=30),
        pd.bdate_range("2025-01-02", periods=3),
    ]
    run, _, _ = make_run(tmp_path, [a, a, a[:3]], dates=dates)
    result = screen_run(run, tmp_path / "selected", enabled=True)
    selected = rows(tmp_path / "selected")
    assert result["retained"] == 3
    assert "time_axis_mismatch" in selected[1][3]["flags"]
    assert "insufficient_samples" in selected[2][3]["flags"]
    other = tmp_path / "budget"
    other.mkdir()
    run, _, _ = make_run(other, [a, a * 0.9, a * 0.8])
    partial = screen_run(run, tmp_path / "partial", enabled=True, pair_budget=0)
    assert partial["status"] == "partial_budget" and partial["retained"] == 3
    assert partial["stats"]["incomplete_candidates"] == 2
    assert not partial["all_retained_pairs_below_threshold"]


def test_lsh_measures_recall_and_exactly_checks_all_exclusions(tmp_path):
    rng = np.random.default_rng(2)
    a = rng.normal(0, 0.01, 40)
    run, _, _ = make_run(tmp_path, [a, a + rng.normal(0, 0.0001, 40), -a, rng.normal(0, 0.01, 40)])
    result = screen_run(run, tmp_path / "lsh", enabled=True, method="lsh")
    assert result["index_audit"]["measured_pairs"] == 6
    assert result["index_audit"]["true_positive_pairs"] == 1
    assert result["index_audit"]["recall"] == 1
    assert not result["all_retained_pairs_below_threshold"]
    assert any(not row[1] for row in rows(tmp_path / "lsh"))
    for _, keep, _, details in rows(tmp_path / "lsh"):
        if not keep:
            assert details["score"] >= 0.95
    observation = {"returns": [("d", float(value)) for value in a]}
    assert list(index_keys(observation, metric="returns", seed=2)) == list(
        index_keys(observation, metric="returns", seed=2)
    )


def test_observation_content_tampering_is_rejected(tmp_path):
    run, _, _ = make_run(tmp_path, [np.arange(30) * 0.001])
    with sqlite3.connect(run / "run.sqlite") as db:
        reference = json.loads(db.execute("SELECT result_json FROM tasks").fetchone()[0])["observations"]
    with sqlite3.connect(run / "observations.sqlite") as db:
        db.execute("DELETE FROM chunks WHERE kind='returns'")
        with pytest.raises(ValueError, match="digest"):
            read_observations(db, reference)


def test_window_and_observation_resource_budget_remain_explicit(tmp_path):
    a = np.random.default_rng(8).normal(0, 0.01, 30)
    run, _, _ = make_run(tmp_path, [a, a * 0.9])
    limited = screen_run(run, tmp_path / "limited", enabled=True, observation_row_budget=10)
    assert limited["status"] == "partial_budget" and limited["retained"] == 2
    assert limited["stats"]["unassessed_resource_candidates"] == 2
    assert all("observation_resource_budget" in row[3]["flags"] for row in rows(tmp_path / "limited"))
    window = screen_run(run, tmp_path / "window", enabled=True, start="2025-01-10", end="2025-02-10", min_trades=0)
    assert window["binding"]["options"]["start"] == "2025-01-10"
    assert window["retained"] == 1
    assert all(row[3]["samples"] < 30 for row in rows(tmp_path / "window"))
