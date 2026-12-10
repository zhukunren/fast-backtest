"""Recompute frozen screening endpoints and explicitly offline budget replays."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import content_hash, read_json, sha256_file


def spearman_coefficient(left: pd.Series, right: pd.Series) -> float | None:
    ranks_left = left.rank(method="average").to_numpy(dtype=float)
    ranks_right = right.rank(method="average").to_numpy(dtype=float)
    if np.std(ranks_left) == 0 or np.std(ranks_right) == 0:
        return None
    return float(np.corrcoef(ranks_left, ranks_right)[0, 1])


def fractional_top_weights(scores: np.ndarray, fraction: float = 0.25) -> np.ndarray:
    """Expected selection under uniform tie-breaking at the fixed top-k boundary."""
    scores = np.asarray(scores, dtype=float)
    if not scores.size or not np.isfinite(scores).all():
        raise ValueError("ranking requires a non-empty finite score array")
    count = max(1, math.ceil(len(scores) * fraction))
    threshold = np.sort(scores)[-count]
    above = scores > threshold
    tied = scores == threshold
    weights = above.astype(float)
    weights[tied] = (count - above.sum()) / tied.sum()
    return weights


def screening_endpoint(frame: pd.DataFrame, score_column: str) -> dict:
    windows = []
    for window, data in frame.groupby("window", sort=True):
        valid = data.loc[data["valid"]]
        if valid.empty:
            raise ValueError(f"no valid outcomes for {window}")
        labels = valid["achieved"].to_numpy(dtype=float)
        score = valid[score_column].to_numpy(dtype=float)
        weights = fractional_top_weights(score)
        selected_successes = float(np.dot(weights, labels))
        base_rate = float(labels.mean())
        precision = selected_successes / float(weights.sum())
        windows.append(
            {
                "window": window,
                "valid_n": len(valid),
                "success_n": int(labels.sum()),
                "selected_n": int(round(weights.sum())),
                "expected_selected_successes": selected_successes,
                "base_rate": base_rate,
                "precision": precision,
                "lift": precision - base_rate,
                "recall": selected_successes / labels.sum() if labels.sum() else None,
            }
        )
    return {"mean_lift": float(np.mean([row["lift"] for row in windows])), "windows": windows}


def cluster_interval(frame: pd.DataFrame, score_column: str, cluster: str, repetitions: int, seed: int) -> list[float]:
    rng = np.random.default_rng(seed)
    group_names = sorted(frame[cluster].unique())
    windows = []
    for _, data in frame.groupby("window", sort=True):
        data = data.reset_index(drop=True)
        windows.append(
            (
                data.valid.to_numpy(),
                data.achieved.to_numpy(dtype=float),
                data[score_column].to_numpy(dtype=float),
                [np.flatnonzero(data[cluster].to_numpy() == group) for group in group_names],
            )
        )
    values = []
    for _ in range(repetitions):
        sampled_groups = rng.integers(0, len(group_names), len(group_names))
        lifts = []
        for valid, achieved, score, indices in windows:
            selected = np.concatenate([indices[index] for index in sampled_groups])
            selected = selected[valid[selected]]
            labels = achieved[selected]
            weights = fractional_top_weights(score[selected])
            lifts.append(float(np.dot(weights, labels) / weights.sum() - labels.mean()))
        values.append(np.mean(lifts))
    return np.quantile(values, [0.025, 0.975]).tolist()


def rank_with_ties(scores: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    return np.lexsort((rng.random(len(scores)), -np.asarray(scores)))


def completed_counts(order, durations, achieved, budgets, upfront=0.0):
    finishes = upfront + np.cumsum(durations[order])
    counts = np.cumsum(achieved[order])
    positions = np.searchsorted(finishes, budgets, side="right")
    return np.where(positions > 0, counts[np.maximum(0, positions - 1)], 0)


def model_costs(root: Path) -> dict:
    result = {"generation": [], "judgments": [], "clarified": []}
    for category, folder in (
        ("generation", "generation"),
        ("judgments", "judgments"),
        ("clarified", "judgments_clarified"),
    ):
        for packet_path in sorted(
            (root / "formal" / folder).glob("*/packet.json"), key=lambda path: str(path).casefold()
        ):
            packet = read_json(packet_path)
            costs = []
            for path in sorted(packet_path.parent.glob("attempt_*/result.json"), key=lambda path: str(path).casefold()):
                run = read_json(path)
                usage = run.get("usage", [])
                final_usage = (usage[-1].get("last") or usage[-1].get("total") or {}) if usage else {}
                costs.append(
                    {
                        "elapsed_sec": run["elapsed_sec"],
                        "turn_wall_sec": run.get("turn_wall_sec"),
                        "thread_start_sec": run.get("thread_start_sec"),
                        "server_startup_sec_shared": run.get("server_startup_sec_shared"),
                        "tokens": final_usage,
                        "status": run["status"],
                        "source_sha256": sha256_file(path),
                    }
                )
            result[category].append(
                {
                    "job_id": packet["job_id"],
                    "model_id": packet["job_id"].split("_")[1],
                    "candidate_ids": packet.get("candidate_ids"),
                    "attempts": costs,
                    "wall_sec": sum(row["elapsed_sec"] for row in costs),
                    "turn_sec": sum(row["turn_wall_sec"] for row in costs if row["turn_wall_sec"] is not None)
                    if all(row["turn_wall_sec"] is not None for row in costs)
                    else None,
                    "successful_wall_sec": sum(row["elapsed_sec"] for row in costs if row["status"] == "completed"),
                }
            )
    return result


def collect(root: Path) -> tuple[pd.DataFrame, dict]:
    protocol = read_json(root / "formal/protocol.json")
    protocol_hash = content_hash(protocol)
    manifest = read_json(root / "formal/candidate_manifest.json")
    plan = read_json(root / "formal/outcome_plan.json")
    locks = {
        key: sha256_file(root / "formal" / filename)
        for key, filename in (
            ("judgments_lock_sha256", "judgments_locked.json"),
            ("clarified_judgments_lock_sha256", "judgments_clarified_locked.json"),
        )
    }
    amendment = read_json(root / "formal/amendments/warmup_coverage_01.json")
    locks = {
        key: sha256_file(root / "formal" / filename)
        for key, filename in (
            ("judgments_lock_sha256", "judgments_locked.json"),
            ("clarified_judgments_lock_sha256", "judgments_clarified_locked.json"),
        )
    }
    amendment = read_json(root / "formal/amendments/warmup_coverage_01.json")
    records = []
    identities = {}
    for source in ("primary", "raw"):
        for candidate in manifest["candidates"]:
            for window in protocol["execution"]["windows"]:
                base = root / "formal/outcomes" / source / window["id"] / candidate["id"]
                launches = root / "formal/launcher" / source / window["id"] / candidate["id"]
                rows = sorted(base.glob("run_*/measurement.json"), key=lambda path: str(path).casefold())
                attempts = sorted(launches.glob("run_*/attempt.json"), key=lambda path: str(path).casefold())
                if candidate["assembly_status"] == "completed" and not attempts:
                    raise ValueError(f"missing scheduled outcome: {source}/{window['id']}/{candidate['id']}")
                for path in attempts + rows:
                    identities[str(path.relative_to(root)).replace("\\", "/")] = sha256_file(path)
                processes = [read_json(path) for path in attempts]
                run = read_json(rows[-1]) if rows else {"status": "infrastructure_failed"}
                if rows and (
                    run["protocol_sha256"] != protocol_hash
                    or run["candidate_source_sha256"] != candidate["source_sha256"]
                    or run["worker_source_sha256"] != plan["worker_sha256"]
                ):
                    raise ValueError("outcome identity mismatch")
                status = run["status"]
                if status == "deferred_resource":
                    raise ValueError("resource-deferred outcome is not a completed experiment")
                valid = status == "completed"
                if valid:
                    if processes[-1]["exit_code"] != 0 or processes[-1]["timed_out"]:
                        raise ValueError("a successful outcome cannot have a failed process")
                    if any(run[key] != value for key, value in locks.items()):
                        raise ValueError("outcome refers to a different score lock")
                    if (
                        run["input_sha256"] != amendment["inputs"][source]["price_sha256"]
                        or run["input_sha256_after_run"] != run["input_sha256"]
                        or run["source_sha256_after_run"] != candidate["source_sha256"]
                    ):
                        raise ValueError("outcome input/source changed")
                if valid:
                    if processes[-1]["exit_code"] != 0 or processes[-1]["timed_out"]:
                        raise ValueError("a successful outcome cannot have a failed process")
                    if any(run[key] != value for key, value in locks.items()):
                        raise ValueError("outcome refers to a different score lock")
                    if (
                        run["input_sha256"] != amendment["inputs"][source]["price_sha256"]
                        or run["input_sha256_after_run"] != run["input_sha256"]
                        or run["source_sha256_after_run"] != candidate["source_sha256"]
                    ):
                        raise ValueError("outcome input/source changed")
                metrics = run.get("metrics") or {}
                present_metrics = [
                    metrics.get(key) for key in ("cum_return", "max_drawdown", "actual_segment_win_rate")
                ]
                if valid and any(value is not None and not math.isfinite(value) for value in present_metrics):
                    raise ValueError("non-finite financial endpoint")
                if (
                    valid
                    and any(value is None for value in present_metrics)
                    and not (
                        metrics.get("signal_stock_count") == 0
                        and metrics.get("actual_segment_trade_count") == 0
                        and metrics.get("actual_segment_win_rate") == 0
                    )
                ):
                    raise ValueError("unexplained missing financial endpoint")
                achieved = bool(valid and run["objective"]["passed"])
                if valid:
                    recalculated = (
                        all(value is not None for value in present_metrics)
                        and metrics["cum_return"] >= 0
                        and metrics["max_drawdown"] <= 0.30
                        and metrics["actual_segment_win_rate"] >= 0.50
                    )
                    if achieved != recalculated:
                        raise ValueError("objective disagrees with frozen thresholds")
                source_tree = ast.parse(candidate.get("source") or "")
                function_nodes = [
                    node for node in source_tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                functional_ast = ast.dump(ast.Module(body=function_nodes, type_ignores=[]), include_attributes=False)
                records.append(
                    {
                        "id": candidate["id"],
                        "family_id": candidate["family_id"],
                        "generation_job": candidate["generation_job"],
                        "generator_id": candidate["generator_id"],
                        "input": source,
                        "window": window["id"],
                        "status": status,
                        "valid": valid,
                        "achieved": achieved,
                        "return": metrics.get("cum_return"),
                        "drawdown": metrics.get("max_drawdown"),
                        "win_rate": metrics.get("actual_segment_win_rate"),
                        "segments": metrics.get("actual_segment_trade_count"),
                        "active_achieved": bool(achieved and metrics.get("actual_segment_trade_count", 0) >= 12),
                        "wall_sec": sum(row["wall_sec"] for row in processes),
                        "session_sec": run.get("session_wall_sec"),
                        "precheck_sec": run.get("precheck_wall_sec"),
                        "peak_rss_bytes": max((row["peak_process_tree_rss_bytes"] for row in processes), default=None),
                        "source_ast_size": sum(1 for _ in ast.walk(source_tree)),
                        "function_ast_hash": hashlib.sha256(functional_ast.encode()).hexdigest(),
                        "attempts": len(processes),
                    }
                )
    frame = pd.DataFrame(records)
    for name, filename in (("original", "judgments_locked"), ("clarified", "judgments_clarified_locked")):
        locked = read_json(root / f"formal/{filename}.json")
        for model in protocol["models"]:
            rows = []
            for job in locked["jobs"]:
                if job["model_id"] != model["id"]:
                    continue
                for score in job["scores"]:
                    for prediction in score["predictions"]:
                        prefix = f"{name}_{model['id']}"
                        rows.append(
                            {
                                "id": score["id"],
                                "window": prediction["window_id"],
                                prefix + "_plausibility": score["financial_plausibility"],
                                prefix + "_joint": prediction["probability_joint_target"],
                                prefix + "_positive": prediction["probability_positive_net_return"],
                            }
                        )
            frame = frame.merge(pd.DataFrame(rows), on=["id", "window"], how="left", validate="many_to_one")
    frame["negative_ast_size"] = -frame["source_ast_size"]
    return frame, {"protocol": protocol, "measurement_hashes": identities, "model_costs": model_costs(root)}


def replay(frame: pd.DataFrame, costs: dict, protocol: dict, timing: str) -> list[dict]:
    rng = np.random.default_rng(protocol["analysis"]["analysis_seed"])
    budgets = np.asarray(protocol["budget_replay"]["time_budgets_sec"], dtype=float)
    repetitions = protocol["budget_replay"]["random_order_repetitions"]
    output = []
    for window, data in frame.groupby("window", sort=True):
        data = data.sort_values("id", kind="mergesort").reset_index(drop=True)
        durations = data.wall_sec.to_numpy(dtype=float)
        labels = data.achieved.to_numpy(dtype=int)
        lookup = {identifier: index for index, identifier in enumerate(data.id)}
        random_counts = np.stack(
            [completed_counts(rng.permutation(len(data)), durations, labels, budgets) for _ in range(repetitions)]
        )
        scenarios = [("random_direct", None, random_counts)]
        for model in protocol["models"]:
            model_id = model["id"]
            score = data[f"original_{model_id}_joint"].to_numpy()
            jobs = [row for row in costs["judgments"] if row["model_id"] == model_id]
            if any(row[timing] is None for row in jobs):
                # Unmeasured failed-turn duration is neither zero nor an observed
                # inference cost. This planned sensitivity is unavailable.
                continue
            total = sum(row[timing] for row in jobs)
            n_top = max(1, math.ceil(len(data) * 0.25))
            ranked, filtered, streaming = [], [], []
            for _ in range(repetitions):
                order = rank_with_ties(score, rng)
                ranked.append(completed_counts(order, durations, labels, budgets, total))
                filtered.append(completed_counts(order[:n_top], durations, labels, budgets, total))
                finish, success, clock = [], [], 0.0
                for job in jobs:
                    clock += job[timing]
                    indices = np.asarray([lookup[identifier] for identifier in job["candidate_ids"]])
                    ordered = indices[rank_with_ties(score[indices], rng)][: max(1, math.ceil(len(indices) * 0.25))]
                    for index in ordered:
                        clock += durations[index]
                        finish.append(clock)
                        success.append(labels[index])
                cumulative = np.cumsum(success)
                positions = np.searchsorted(finish, budgets, side="right")
                streaming.append(np.where(positions > 0, cumulative[np.maximum(0, positions - 1)], 0))
            scenarios.extend(
                [
                    ("global_ranking", model_id, np.asarray(ranked)),
                    ("global_top_quarter", model_id, np.asarray(filtered)),
                    ("streaming_top_quarter", model_id, np.asarray(streaming)),
                ]
            )
        for policy, model_id, counts in scenarios:
            for i, budget in enumerate(budgets):
                output.append(
                    {
                        "window": window,
                        "policy": policy,
                        "judge": model_id,
                        "timing": timing,
                        "budget_sec": float(budget),
                        "mean_achievements": float(counts[:, i].mean()),
                        "probability_any_achievement": float((counts[:, i] > 0).mean()),
                        "conditional_randomization_quantiles": np.quantile(counts[:, i], [0.025, 0.975]).tolist(),
                    }
                )
    return output


def analyze(root: Path, repetitions: int | None = None) -> dict:
    frame, evidence = collect(root)
    protocol = evidence["protocol"]
    count = repetitions or protocol["analysis"]["bootstrap_repetitions"]
    rows = []
    for source, cohort in frame.groupby("input", sort=True):
        for kind in ("original", "clarified"):
            for model in protocol["models"]:
                prefix = f"{kind}_{model['id']}"
                point = screening_endpoint(cohort, prefix + "_joint")
                point.update(
                    {
                        "input": source,
                        "judgment": kind,
                        "model": model["id"],
                        "family_bootstrap_ci": cluster_interval(
                            cohort, prefix + "_joint", "family_id", count, protocol["analysis"]["analysis_seed"]
                        ),
                        "generation_batch_bootstrap_ci": cluster_interval(
                            cohort,
                            prefix + "_joint",
                            "generation_job",
                            count,
                            protocol["analysis"]["analysis_seed"] + 1,
                        ),
                    }
                )
                active = cohort.copy()
                active["achieved"] = active["active_achieved"]
                point["activity_sensitivity"] = screening_endpoint(active, prefix + "_joint")
                point["auxiliary"] = []
                for window, data in cohort.groupby("window", sort=True):
                    valid = data.loc[data.valid]
                    labels = valid.achieved.astype(float).to_numpy()
                    probability = valid[prefix + "_joint"].to_numpy()
                    observed_returns = valid.loc[valid["return"].notna()]
                    rho = spearman_coefficient(observed_returns[prefix + "_plausibility"], observed_returns["return"])
                    positive = observed_returns.copy()
                    positive["achieved"] = positive["return"] > 0
                    point["auxiliary"].append(
                        {
                            "window": window,
                            "plausibility_return_spearman": rho,
                            "return_available_n": len(observed_returns),
                            "brier": float(np.mean((probability - labels) ** 2)),
                            "scenario_base_rate_brier": float(np.mean((labels.mean() - labels) ** 2)),
                            "positive_return_screening": screening_endpoint(positive, prefix + "_positive"),
                            "plausibility_score_min": float(valid[prefix + "_plausibility"].min()),
                            "plausibility_score_max": float(valid[prefix + "_plausibility"].max()),
                        }
                    )
                rows.append(point)
    primary = frame.loc[frame.input == "primary"]
    cohorts = []
    for (source, window), data in frame.groupby(["input", "window"], sort=True):
        cohorts.append(
            {
                "input": source,
                "window": window,
                "status_counts": dict(Counter(data.status)),
                "candidates": len(data),
                "achievements": int(data.achieved.sum()),
                "activity_achievements": int(data.active_achieved.sum()),
                "positive_return": int((data["return"] > 0).sum()),
                "return_unavailable_n": int(data["return"].isna().sum()),
                "wall_sec_total": float(data.wall_sec.sum()),
                "wall_sec_quantiles": np.quantile(data.wall_sec, [0, 0.25, 0.5, 0.75, 1]).tolist(),
                "session_sec_median": float(data.session_sec.median()),
                "precheck_sec_median": float(data.precheck_sec.median()),
                "rss_max_bytes": int(data.peak_rss_bytes.max()),
            }
        )
    return {
        "schema_version": 1,
        "role": "formal_analysis",
        "protocol_sha256": content_hash(protocol),
        "bootstrap_repetitions": count,
        "implementation_sha256": sha256_file(Path(__file__)),
        "tie_rule": "ceil(n/4) valid candidates; expected selection under uniform tie-breaking at the threshold",
        "base_rate_brier_note": "descriptive in-sample scenario base rate, not an independently fitted predictor",
        "cohorts": cohorts,
        "screening": rows,
        "ast_heuristic": screening_endpoint(primary, "negative_ast_size"),
        "replay": replay(primary, evidence["model_costs"], protocol, "wall_sec")
        + replay(primary, evidence["model_costs"], protocol, "turn_sec")
        + replay(primary, evidence["model_costs"], protocol, "successful_wall_sec"),
        "replay_unavailable": [
            {
                "timing": "turn_sec",
                "model": model["id"],
                "reason": "At least one retained attempt has no completed turn-event interval; no zero imputation.",
            }
            for model in protocol["models"]
            if any(
                row["turn_sec"] is None
                for row in evidence["model_costs"]["judgments"]
                if row["model_id"] == model["id"]
            )
        ],
        "successful_wall_sensitivity_note": "Post hoc infrastructure diagnostic: charge observed successful scoring attempts only. It is a conditional retry-free scenario, not the measured full-cost workflow and not the primary result.",
        "model_costs": evidence["model_costs"],
        "candidate_records": frame.astype(object).where(frame.notna(), None).to_dict(orient="records"),
        "measurement_hashes": evidence["measurement_hashes"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = ROOT / "output/paper_q2_20261028"
    result = analyze(root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"cohorts": result["cohorts"], "primary": result["screening"][0]}, indent=2))


if __name__ == "__main__":
    main()
