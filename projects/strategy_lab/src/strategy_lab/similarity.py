"""Independent, opt-in redundancy selection from actual account observations.

Greedy selection compares only against retained representatives. A path through
other discarded candidates never creates a transitive similarity relation.
The exact mode is a small-workload oracle; the LSH mode has bounded retrieval
and reports sampled recall, never a guarantee about unexamined pairs.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from collections import OrderedDict
from pathlib import Path

import numpy as np

from .identity import canonical, digest, write_json
from .observations import ObservationResourceLimit, read_observations
from .validity import validity_status

ALGORITHM = "anchored-greedy-account-similarity-v1"
SELECTION_SCHEMA = "strategy-lab-selection-v1"


def return_correlation(left, right):
    """Strict date alignment, finite daily returns, signed Pearson correlation."""
    if [item[0] for item in left] != [item[0] for item in right]:
        return None, "time_axis_mismatch"
    if len(left) < 2:
        return None, "insufficient_samples"
    if any(item[1] is None for item in (*left, *right)):
        return None, "missing_returns"
    a = np.asarray([item[1] for item in left], dtype=float)
    b = np.asarray([item[1] for item in right], dtype=float)
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        return None, "missing_returns"
    a, b = a - np.mean(a), b - np.mean(b)
    norm_a, norm_b = np.linalg.norm(a), np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return None, "zero_variance"
    value = float(np.dot(a / norm_a, b / norm_b))
    return min(1.0, max(-1.0, value)), "measured"


def event_overlap(left, right):
    a, b = set(map(tuple, left)), set(map(tuple, right))
    if not a or not b:
        return None, "insufficient_events"
    return len(a & b) / len(a | b), "measured"


def index_keys(observation, *, metric, seed, tables=8, bits=8):
    """Deterministic sign projections / minhash, used only to recall suspects."""
    if metric == "returns":
        values = np.asarray([item[1] for item in observation["returns"]], dtype=float)
        values = values - np.mean(values)
        rng = np.random.default_rng(seed)
        for table in range(tables):
            # One table at a time bounds memory independently of candidate count.
            planes = rng.integers(0, 2, size=(bits, len(values)), dtype=np.int8) * 2 - 1
            signature = np.packbits(planes @ values >= 0).tobytes().hex()
            yield f"r:{table}:{signature}"
    else:
        events = [canonical(item) for item in set(map(tuple, observation["events"]))]
        for table in range(tables):
            signature = min(hashlib.sha256(f"{seed}:{table}:{event}".encode()).hexdigest() for event in events)
            yield f"e:{table}:{signature}"


def _score(a, b, metric):
    if metric == "returns":
        return return_correlation(a["returns"], b["returns"])
    if [item[0] for item in a["returns"]] != [item[0] for item in b["returns"]]:
        return None, "time_axis_mismatch"
    return event_overlap(a["events"], b["events"])


def _chain(previous, value):
    return hashlib.sha256(bytes.fromhex(previous) + canonical(value).encode()).hexdigest()


def selection_digest(db):
    value = digest({"schema": SELECTION_SCHEMA})
    for row in db.execute(
        "SELECT seq,candidate_id,parent_id,keep,representative_id,eligible,context,timeline,exact_key,reference_json,rank_key,details_json FROM selection ORDER BY seq"
    ):
        value = _chain(value, list(row))
    return value


def comparisons_digest(db):
    value = digest({"schema": SELECTION_SCHEMA, "kind": "measured_pairs"})
    for row in db.execute("SELECT left_id,right_id,score,measurement_status FROM pairs ORDER BY left_id,right_id"):
        value = _chain(value, list(row))
    return value


def _audit_index(db, load, options):
    rows = list(
        db.execute(
            "SELECT candidate_id,context,timeline FROM selection WHERE eligible=1 ORDER BY seq LIMIT ?",
            (options["audit_sample"],),
        )
    )
    measured = positives = recalled = retrieved = false_positive = 0
    signatures = {row[0]: set(index_keys(load(row[0]), metric=options["metric"], seed=options["seed"])) for row in rows}
    for index, (left, context, timeline) in enumerate(rows):
        for right, other_context, other_timeline in rows[:index]:
            if context != other_context or timeline != other_timeline:
                continue
            if measured >= options["audit_pair_budget"]:
                break
            score, _ = _score(load(left), load(right), options["metric"])
            measured += 1
            hit = bool(signatures[left] & signatures[right])
            positive = score is not None and score >= options["threshold"]
            positives += positive
            recalled += positive and hit
            retrieved += hit
            false_positive += hit and not positive
    return {
        "sample_candidates": len(rows),
        "measured_pairs": measured,
        "true_positive_pairs": positives,
        "recalled_true_positive_pairs": recalled,
        "false_negative_pairs": positives - recalled,
        "false_positive_retrieved_pairs": false_positive,
        "retrieved_pairs": retrieved,
        "recall": recalled / positives if positives else None,
        "scope": "deterministic prefix sample; index retrieval only; no whole-universe recall guarantee",
    }


def screen_run(
    run,
    output,
    *,
    enabled=False,
    method="exact",
    metric="returns",
    threshold=0.95,
    start=None,
    end=None,
    min_samples=20,
    min_trades=1,
    representative="first",
    seed=0,
    pair_budget=100000,
    retrieval_budget=1000000,
    audit_sample=32,
    audit_pair_budget=10000,
    observation_row_budget=100000,
):
    from core.runtime.output_lock import output_run_lock

    if method not in {"exact", "lsh"} or metric not in {"returns", "events"} or representative not in {"first", "hash"}:
        raise ValueError("unknown similarity metric, method or representative rule")
    if not math.isfinite(threshold) or not 0 < threshold <= 1:
        raise ValueError("similarity threshold must be in (0,1]; negative correlation is retained")
    if (
        min_samples < 2
        or min_trades < 0
        or pair_budget < 0
        or retrieval_budget < 0
        or audit_sample < 0
        or audit_pair_budget < 0
        or observation_row_budget < 1
    ):
        raise ValueError("invalid similarity sample/trade/resource limits")
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("similarity seed must be a uint32")
    import datetime

    for value in (start, end):
        if value is not None and datetime.date.fromisoformat(value).isoformat() != value:
            raise ValueError("screening dates must be YYYY-MM-DD")
    if start and end and start > end:
        raise ValueError("screening start must precede end")
    run, output = Path(run).resolve(), Path(output).resolve()
    if output == run or run in output.parents:
        raise ValueError("selection output must be independent of the original run")
    source_manifest = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
    frozen_directory = Path(source_manifest["candidate_directory"]).resolve()
    if output == frozen_directory or frozen_directory in output.parents:
        raise ValueError("selection output must be independent of the original candidate catalog")
    if output.exists() and any(sorted(output.iterdir(), key=lambda path: path.name.casefold())):
        raise ValueError("selection output must be new/empty")
    options = {
        "enabled": enabled,
        "method": method,
        "metric": metric,
        "threshold": threshold,
        "start": start,
        "end": end,
        "min_samples": min_samples,
        "min_trades": min_trades,
        "representative": representative,
        "seed": seed,
        "pair_budget": pair_budget,
        "retrieval_budget": retrieval_budget,
        "audit_sample": audit_sample,
        "audit_pair_budget": audit_pair_budget,
        "observation_row_budget": observation_row_budget,
    }
    output.mkdir(parents=True, exist_ok=True)
    with output_run_lock(output, purpose="strategy_similarity_selection"):
        from .measurement import resource_measurement

        with resource_measurement() as measured:
            result = _screen(run, output, options)
        result["measurement"] = measured
        write_json(output / "selection_manifest.json", result)
        return result


def _screen(run, output, options):
    from .candidates import open_candidates

    started = time.perf_counter()
    manifest = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
    if digest(manifest["binding"]) != manifest["identity"]:
        raise ValueError("source run manifest identity differs")
    catalog = open_candidates(manifest["candidate_directory"], require_current_runtime=False)
    if (
        catalog.binding != manifest["binding"]["candidate_catalog"]
        or catalog.program.source_sha256 != manifest["binding"]["source"]
    ):
        raise ValueError("selection source differs from the frozen candidate binding")
    if output == catalog.directory or catalog.directory in output.parents:
        raise ValueError("selection output must be independent of the original candidate catalog")
    source = sqlite3.connect((run / "run.sqlite").as_uri() + "?mode=ro", uri=True)
    evidence = (
        sqlite3.connect((run / "observations.sqlite").as_uri() + "?mode=ro", uri=True)
        if (run / "observations.sqlite").exists()
        else None
    )
    db = sqlite3.connect(output / "selection.sqlite")
    db.row_factory = sqlite3.Row
    cache = OrderedDict()
    stats = {
        "exact_comparisons": 0,
        "retrieved_candidates": 0,
        "observed_exact_duplicates": 0,
        "incomplete_candidates": 0,
        "false_exclusions_against_exact_metric": 0,
        "unassessed_resource_candidates": 0,
    }

    def load(candidate_id):
        if candidate_id in cache:
            cache.move_to_end(candidate_id)
            return cache[candidate_id]
        row = db.execute("SELECT reference_json FROM selection WHERE candidate_id=?", (candidate_id,)).fetchone()
        observation = read_observations(
            evidence,
            json.loads(row[0]),
            start=options["start"],
            end=options["end"],
            max_rows=options["observation_row_budget"],
        )
        cache[candidate_id] = observation
        while len(cache) > 8:
            cache.popitem(last=False)
        return observation

    try:
        source.execute("BEGIN")
        stored = source.execute("SELECT value FROM metadata WHERE key='identity'").fetchone()
        if stored is None or stored[0] != manifest["identity"]:
            raise ValueError("source run ledger identity differs")
        if evidence is not None:
            evidence.execute("BEGIN")
        db.executescript("""
            PRAGMA cache_size=-8192;
            CREATE TABLE selection(seq INTEGER NOT NULL UNIQUE,candidate_id TEXT PRIMARY KEY,parent_id TEXT,
                keep INTEGER NOT NULL DEFAULT 1,representative_id TEXT,eligible INTEGER NOT NULL,
                context TEXT,timeline TEXT,exact_key TEXT,reference_json TEXT,rank_key TEXT NOT NULL,details_json TEXT NOT NULL);
            CREATE INDEX representatives ON selection(keep,eligible,rank_key,seq);
            CREATE TABLE exact_seen(context TEXT,timeline TEXT,exact_key TEXT,representative_id TEXT,
                PRIMARY KEY(context,timeline,exact_key));
            CREATE TABLE buckets(context TEXT,timeline TEXT,bucket TEXT,candidate_id TEXT,
                PRIMARY KEY(context,timeline,bucket,candidate_id)) WITHOUT ROWID;
            CREATE TABLE pairs(left_id TEXT,right_id TEXT,score REAL,measurement_status TEXT);
        """)
        source_digest = digest({"run": manifest["identity"]})
        baselines = {}
        with catalog.snapshot() as frozen:
            frozen_rows = iter(catalog.records(frozen))
            record = next(frozen_rows, None)
            for seq, candidate_id, payload_json, state, encoded in source.execute(
                "SELECT seq,candidate_id,parameters_json,state,result_json FROM tasks ORDER BY seq"
            ):
                while record is not None and record.seq < seq:
                    record = next(frozen_rows, None)
                if (
                    record is None
                    or record.seq != seq
                    or record.candidate_id != candidate_id
                    or canonical(record.payload) != canonical(json.loads(payload_json))
                ):
                    raise ValueError("run task differs from its frozen candidate")
                result = json.loads(encoded) if encoded else {}
                reference = result.get("observations")
                status = result.get("status", state)
                validity = validity_status(result, candidate_id)
                flags = []
                timeline = context = exact_key = None
                observation = None
                trades, trade_basis = None, "unknown"
                if state != "done" or status not in {"completed", "no_signal"}:
                    flags.append("not_executed_successfully")
                if validity != "passed":
                    flags.append(f"validity_{validity}")
                if not flags and (not reference or evidence is None):
                    flags.append("missing_account_evidence")
                if not flags:
                    if reference.get("candidate_id") != candidate_id or reference.get("context") != result.get(
                        "strategy_evidence", {}
                    ).get("behavior_context"):
                        raise ValueError("account observation ownership/context differs from its result")
                    try:
                        observation = read_observations(
                            evidence,
                            reference,
                            start=options["start"],
                            end=options["end"],
                            max_rows=options["observation_row_budget"],
                        )
                    except ObservationResourceLimit:
                        flags.append("observation_resource_budget")
                        stats["unassessed_resource_candidates"] += 1
                        observation = {"returns": [], "events": []}
                    daily = observation["returns"]
                    timeline = digest([item[0] for item in daily])
                    context = reference["context"]
                    if len(daily) < options["min_samples"]:
                        flags.append("insufficient_samples")
                    _, quality = return_correlation(daily, daily)
                    if quality != "measured":
                        flags.append(quality)
                    if context in baselines and baselines[context] != timeline:
                        flags.append("time_axis_mismatch")
                    elif daily:
                        baselines[context] = timeline
                    if reference["events_available"]:
                        trades = len({tuple(event) for event in observation["events"] if event[2] == "buy"})
                        trade_basis = "distinct date/stock/buy events in window"
                    else:
                        trades = (
                            reference.get("trade_count")
                            if options["start"] is None and options["end"] is None
                            else None
                        )
                        trade_basis = (
                            "framework actual segment count for full run"
                            if trades is not None
                            else "unknown in selected window"
                        )
                    if trades is None:
                        flags.append("trade_count_unknown")
                    elif trades < options["min_trades"]:
                        flags.append("low_trade_count")
                    if options["metric"] == "events" and not reference["events_available"]:
                        flags.append("events_unavailable")
                    if options["metric"] == "events" and not observation["events"]:
                        flags.append("insufficient_events")
                    if daily and all(item[1] is not None for item in daily):
                        exact_key = digest(
                            daily if options["metric"] == "returns" else sorted(set(map(tuple, observation["events"])))
                        )
                details = {
                    "candidate_id": candidate_id,
                    "parent_id": record.parent_id,
                    "execution_status": status,
                    "validity_status": validity,
                    "screen_type": "unassessed",
                    "score": None,
                    "score_metric": None,
                    "threshold": options["threshold"],
                    "metric": options["metric"],
                    "window": [options["start"], options["end"]],
                    "flags": sorted(set(flags)),
                    "samples": len(observation["returns"]) if observation else 0,
                    "trade_count": trades,
                    "trade_count_basis": trade_basis,
                    "reason": "insufficient evidence" if flags else "no measured redundancy",
                    "comparison_complete": True,
                }
                # Unknown trade count may be explicitly accepted by setting min_trades=0.
                blockers = set(flags) - ({"trade_count_unknown"} if options["min_trades"] == 0 else set())
                eligible = not blockers
                details["comparison_complete"] = eligible
                rank = (
                    f"{seq:020d}" if options["representative"] == "first" else digest([options["seed"], candidate_id])
                )
                db.execute(
                    "INSERT INTO selection(seq,candidate_id,parent_id,eligible,context,timeline,exact_key,reference_json,rank_key,details_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        seq,
                        candidate_id,
                        record.parent_id,
                        int(eligible),
                        context,
                        timeline,
                        exact_key,
                        canonical(reference) if reference else None,
                        rank,
                        canonical(details),
                    ),
                )
                source_digest = _chain(source_digest, [seq, candidate_id, state, status, validity, reference])
        db.commit()
        # Only a bounded cursor and eight series are resident; candidates/indexes live on disk.
        for row in db.execute("SELECT * FROM selection ORDER BY rank_key,seq"):
            candidate_id = row["candidate_id"]
            details = json.loads(row["details_json"])
            representative_id = None
            if (
                row["exact_key"]
                and "time_axis_mismatch" not in details["flags"]
                and (options["metric"] != "events" or "events_unavailable" not in details["flags"])
            ):
                duplicate = db.execute(
                    "SELECT representative_id FROM exact_seen WHERE context=? AND timeline=? AND exact_key=?",
                    (row["context"], row["timeline"], row["exact_key"]),
                ).fetchone()
                if duplicate:
                    representative_id = duplicate[0]
                    stats["observed_exact_duplicates"] += 1
                    details.update(
                        screen_type="observed_returns_equal"
                        if options["metric"] == "returns"
                        else "observed_event_set_equal",
                        score=1.0,
                        score_metric="exact_observation_equality_indicator",
                        threshold=1.0,
                        similar_to=representative_id,
                        reason="equal selected observations within this data/config/window; no semantic equivalence",
                    )
            if representative_id is None and row["eligible"]:
                observation = load(candidate_id)
                remaining = max(0, options["pair_budget"] - stats["exact_comparisons"])
                retrieval_remaining = max(0, options["retrieval_budget"] - stats["retrieved_candidates"])
                if options["method"] == "exact":
                    suspects = db.execute(
                        "SELECT candidate_id FROM selection WHERE keep=1 AND representative_id=candidate_id AND eligible=1 AND context=? AND timeline=? ORDER BY rank_key,seq LIMIT ?",
                        (row["context"], row["timeline"], min(remaining, retrieval_remaining) + 1),
                    )
                else:
                    keys = list(index_keys(observation, metric=options["metric"], seed=options["seed"]))
                    marks = ",".join("?" for _ in keys)
                    suspects = db.execute(
                        f"SELECT DISTINCT s.candidate_id,s.rank_key,s.seq FROM buckets b JOIN selection s ON s.candidate_id=b.candidate_id WHERE b.context=? AND b.timeline=? AND b.bucket IN ({marks}) ORDER BY s.rank_key,s.seq LIMIT ?",
                        (row["context"], row["timeline"], *keys, min(remaining, retrieval_remaining) + 1),
                    )
                for suspect in suspects:
                    if (
                        stats["exact_comparisons"] >= options["pair_budget"]
                        or stats["retrieved_candidates"] >= options["retrieval_budget"]
                    ):
                        details["comparison_complete"] = False
                        details["reason"] = "comparison budget exhausted; unexamined representative pairs remain"
                        details["unexamined_from_representative"] = suspect[0]
                        stats["incomplete_candidates"] += 1
                        break
                    other = suspect[0]
                    stats["retrieved_candidates"] += 1
                    score, quality = _score(observation, load(other), options["metric"])
                    stats["exact_comparisons"] += 1
                    db.execute("INSERT INTO pairs VALUES (?,?,?,?)", (candidate_id, other, score, quality))
                    if score is not None and score >= options["threshold"]:
                        representative_id = other
                        details.update(
                            screen_type="approximate_redundancy",
                            score=score,
                            score_metric="pearson_daily_net_returns"
                            if options["metric"] == "returns"
                            else "dated_directional_event_jaccard",
                            similar_to=other,
                            reason="directly measured similarity to retained representative",
                        )
                        break
            invalid = details["validity_status"] == "failed"
            if invalid:
                details.update(screen_type="invalid_result", reason="candidate failed the panel prefix check")
            keep = not options["enabled"] or (representative_id is None and not invalid)
            if keep:
                representative_id = candidate_id
                if row["exact_key"]:
                    db.execute(
                        "INSERT OR IGNORE INTO exact_seen VALUES (?,?,?,?)",
                        (row["context"], row["timeline"], row["exact_key"], candidate_id),
                    )
                if row["eligible"] and options["method"] == "lsh":
                    for key in index_keys(load(candidate_id), metric=options["metric"], seed=options["seed"]):
                        db.execute(
                            "INSERT INTO buckets VALUES (?,?,?,?)", (row["context"], row["timeline"], key, candidate_id)
                        )
            details.update(keep=keep, representative_id=representative_id, selection_enabled=options["enabled"])
            db.execute(
                "UPDATE selection SET keep=?,representative_id=?,details_json=? WHERE candidate_id=?",
                (int(keep), representative_id, canonical(details), candidate_id),
            )
        db.commit()
        audit = _audit_index(db, load, options) if options["method"] == "lsh" else {"scope": "exact reference mode"}
        counts = dict(db.execute("SELECT keep,COUNT(*) FROM selection GROUP BY keep"))
        content = selection_digest(db)
        pair_content = comparisons_digest(db)
        identity = {
            "schema": SELECTION_SCHEMA,
            "algorithm": ALGORITHM,
            "source_run": manifest["identity"],
            "source_results": source_digest,
            "candidate_catalog": catalog.binding,
            "options": options,
        }
        identity["selection_digest"] = content
        identity["comparisons_digest"] = pair_content
        result = {
            "schema": SELECTION_SCHEMA,
            "algorithm": ALGORITHM,
            "identity": digest(identity),
            "binding": identity,
            "status": "partial_budget"
            if stats["incomplete_candidates"] or stats["unassessed_resource_candidates"]
            else "completed",
            "source_run_directory": str(run),
            "candidate_directory": str(catalog.directory),
            "selection_digest": content,
            "comparisons_digest": pair_content,
            "retained": counts.get(1, 0),
            "excluded": counts.get(0, 0),
            "stats": stats,
            "index_audit": audit,
            "wall_sec": time.perf_counter() - started,
            "all_retained_pairs_below_threshold": options["enabled"]
            and options["method"] == "exact"
            and not stats["incomplete_candidates"]
            and db.execute("SELECT 1 FROM selection WHERE keep=1 AND eligible=0 LIMIT 1").fetchone() is None,
            "scope": "development-window selection from observed account outputs; no result reuse or out-of-sample evidence",
            "resources": {
                "series_cache_entries": 8,
                "per_candidate_observation_row_budget": options["observation_row_budget"],
                "sqlite_cache_mib": 8,
                "selection_bytes": (output / "selection.sqlite").stat().st_size,
            },
        }
        write_json(output / "selection_manifest.json", result)
        return result
    finally:
        source.close()
        if evidence is not None:
            evidence.close()
        db.close()


def read_selection(directory, catalog):
    from .selection_source import SelectionSource

    directory = Path(directory).resolve()
    manifest = json.loads((directory / "selection_manifest.json").read_text(encoding="utf-8"))
    if (
        manifest.get("schema") != SELECTION_SCHEMA
        or digest(manifest["binding"]) != manifest["identity"]
        or manifest["binding"]["candidate_catalog"] != catalog.binding
        or manifest["selection_digest"] != manifest["binding"]["selection_digest"]
    ):
        raise ValueError("selection identity/source differs from the frozen catalog")
    db = sqlite3.connect((directory / "selection.sqlite").as_uri() + "?mode=ro", uri=True)
    try:
        db.execute("PRAGMA cache_size=-2048")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if selection_digest(db) != manifest["selection_digest"]:
            raise ValueError("selection content digest differs")
        if (
            comparisons_digest(db) != manifest["binding"].get("comparisons_digest")
            or manifest.get("comparisons_digest") != manifest["binding"]["comparisons_digest"]
        ):
            raise ValueError("selection measured-pair digest differs")
        count = db.execute("SELECT COUNT(*) FROM selection WHERE keep=1").fetchone()[0]
        if count != manifest["retained"]:
            raise ValueError("selection retained count differs")
        return SelectionSource(db, manifest, count), manifest
    except BaseException:
        db.close()
        raise
