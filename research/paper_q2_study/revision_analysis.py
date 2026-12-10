"""Exploratory influence, cost and activity analyses of the frozen paper cohort."""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pandas as pd

from tools.paper_q2_study.analyze_formal import cluster_interval, fractional_top_weights, screening_endpoint
from tools.paper_q2_study.common import read_json, sha256_file


def grouping_map(root: Path, frame: pd.DataFrame) -> pd.DataFrame:
    mapping = (
        frame.loc[frame.input == "primary", ["id", "family_id", "generation_job", "generator_id"]]
        .drop_duplicates()
        .sort_values("id")
    )
    locked = read_json(root / "formal/judgments_locked.json")
    for model in ("astra", "sol"):
        jobs = {row["id"]: job["job_id"] for job in locked["jobs"] if job["model_id"] == model for row in job["scores"]}
        mapping[f"judge_{model}_batch"] = mapping.id.map(jobs)
    if mapping.isna().any().any() or mapping.id.duplicated().any():
        raise ValueError("incomplete grouping map")
    return mapping


def group_relationships(mapping: pd.DataFrame):
    groups = ["family_id", "generation_job", "judge_astra_batch", "judge_sol_batch"]
    pairs = []
    for i, left in enumerate(groups):
        for right in groups[i + 1 :]:
            cross = pd.crosstab(mapping[left], mapping[right])
            pairs.append(
                {
                    "left": left,
                    "right": right,
                    "nonempty_intersections": int((cross > 0).sum().sum()),
                    "left_nested_in_right": bool(((cross > 0).sum(axis=1) == 1).all()),
                    "right_nested_in_left": bool(((cross > 0).sum(axis=0) == 1).all()),
                }
            )
    # Connected components describe whether a one-way independent partition can
    # preserve *all* observed group links; they are not resampling units we invent.
    unseen = set(mapping.id)
    components = []
    while unseen:
        component = {min(unseen)}
        while True:
            old = len(component)
            members = mapping.loc[mapping.id.isin(component)]
            for group in groups:
                component.update(mapping.loc[mapping[group].isin(members[group]), "id"])
            if len(component) == old:
                break
        unseen -= component
        components.append(sorted(component))
    return {
        "relationships": pairs,
        "all_link_component_sizes": [len(x) for x in components],
        "group_counts": {g: int(mapping[g].nunique()) for g in groups},
    }


def paired_judge_interval(frame, repetitions, seed):
    rng = np.random.default_rng(seed)
    families = sorted(frame.family_id.unique())
    scenarios = []
    for _, data in frame.groupby("window", sort=True):
        data = data.reset_index(drop=True)
        scenarios.append(
            (
                data.achieved.to_numpy(dtype=float),
                data.original_astra_joint.to_numpy(),
                data.original_sol_joint.to_numpy(),
                [np.flatnonzero(data.family_id.to_numpy() == x) for x in families],
            )
        )
    draws = []
    for _ in range(repetitions):
        sampled = rng.integers(0, len(families), len(families))
        differences = []
        for labels, astra, sol, indices in scenarios:
            selected = np.concatenate([indices[x] for x in sampled])
            wa, ws = fractional_top_weights(astra[selected]), fractional_top_weights(sol[selected])
            differences.append(float(np.dot(wa, labels[selected]) / wa.sum() - np.dot(ws, labels[selected]) / ws.sum()))
        draws.append(np.mean(differences))
    point = (
        screening_endpoint(frame, "original_astra_joint")["mean_lift"]
        - screening_endpoint(frame, "original_sol_joint")["mean_lift"]
    )
    return {
        "astra_minus_sol_lift": point,
        "paired_family_percentile_interval": np.quantile(draws, [0.025, 0.975]).tolist(),
        "repetitions": repetitions,
    }


def static_features(root):
    manifest = read_json(root / "formal/candidate_manifest.json")
    output = []
    for candidate in manifest["candidates"]:
        tree = ast.parse(candidate["source"])
        functions = ast.Module(
            body=[x for x in tree.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))], type_ignores=[]
        )
        nodes = list(ast.walk(functions))
        output.append(
            {
                "id": candidate["id"],
                "function_ast_nodes": len(nodes),
                "comparison_nodes": sum(isinstance(x, ast.Compare) for x in nodes),
                "temporal_calls": sum(
                    isinstance(x, ast.Call)
                    and isinstance(x.func, ast.Attribute)
                    and x.func.attr in {"rolling", "shift", "ewm", "diff", "pct_change"}
                    for x in nodes
                ),
                "numeric_literals": sum(isinstance(x, ast.Constant) and type(x.value) in (int, float) for x in nodes),
            }
        )
    return pd.DataFrame(output)


def screening_diagnostics(root, frame, mapping, repetitions=10000, seed=20261030):
    primary = frame.loc[frame.input == "primary"].merge(
        mapping[["id", "judge_astra_batch", "judge_sol_batch"]], on="id", validate="many_to_one"
    )
    score = "original_astra_joint"
    influences = []
    for group in ("family_id", "generation_job", "judge_astra_batch"):
        for value in sorted(primary[group].unique()):
            result = screening_endpoint(primary.loc[primary[group] != value], score)
            influences.append({"group": group, "omitted": value, **result})
    within = [
        {"generator": generator, "judge": judge, **screening_endpoint(data, f"original_{judge}_joint")}
        for generator, data in primary.groupby("generator_id", sort=True)
        for judge in ("astra", "sol")
    ]
    features = static_features(root)
    enriched = primary.merge(features, on="id", validate="many_to_one")
    baselines = []
    for name in features.columns:
        if name == "id":
            continue
        enriched["static_score"] = -enriched[name]
        baselines.append(
            {"feature": name, "direction": "ascending complexity", **screening_endpoint(enriched, "static_score")}
        )
    components = []
    for window, data in primary.groupby("window", sort=True):
        weights = fractional_top_weights(data[score].to_numpy())
        tests = {
            "nonnegative_return": data["return"] >= 0,
            "drawdown_at_most_30pct": data.drawdown <= 0.3,
            "segment_win_rate_at_least_50pct": data.win_rate >= 0.5,
            "at_least_12_segments": data.segments >= 12,
            "joint": data.achieved,
            "joint_and_12_segments": data.active_achieved,
        }
        for name, label in tests.items():
            values = label.to_numpy(dtype=float)
            precision = float(np.dot(weights, values) / weights.sum())
            components.append(
                {
                    "window": window,
                    "endpoint": name,
                    "base_rate": float(values.mean()),
                    "selected_rate": precision,
                    "lift": precision - float(values.mean()),
                    "available_n": 63 if name in ("nonnegative_return", "drawdown_at_most_30pct") else 64,
                    "denominator": "all 64 candidates; missing return/drawdown does not meet the component",
                }
            )
    return {
        "influence": influences,
        "within_generator": within,
        "paired_judges": paired_judge_interval(primary, repetitions, seed),
        "judge_batch_interval": cluster_interval(primary, score, "judge_astra_batch", repetitions, seed + 1),
        "static_baselines": baselines,
        "label_components": components,
    }, features


def stationary_crossovers(frame, costs):
    records = []
    for judge in ("astra", "sol"):
        jobs = [x for x in costs["judgments"] if x["model_id"] == judge]
        for window, data in frame.loc[frame.input == "primary"].groupby("window", sort=True):
            row = screening_endpoint(data, f"original_{judge}_joint")["windows"][0]
            p, q = row["base_rate"], row["precision"]
            limit = 0.25 * (q / p - 1) if p else None
            for timing in ("wall_sec", "successful_wall_sec"):
                a = sum(x[timing] for x in jobs) / len(data)
                e = float(data.wall_sec.mean())
                records.append(
                    {
                        "judge": judge,
                        "window": window,
                        "timing": timing,
                        "base_rate": p,
                        "precision": q,
                        "a_sec": a,
                        "observed_e_sec": e,
                        "a_over_e_upper_bound": limit,
                        "evaluation_break_even_sec": a / limit if limit is not None and limit > 0 else None,
                        "observed_e_multiplier_to_break_even": a / limit / e
                        if limit is not None and limit > 0
                        else None,
                        "interpretation": "stationary equal-cost approximation; not finite-pool or measured platform performance",
                    }
                )
    return records


def activity_record(folder: Path, row: dict):
    daily_path, fills_path, segments_path = (
        folder / name for name in ("daily_state_df.csv", "fills_df.csv", "trade_segments_df.csv")
    )
    result = {
        k: row[k]
        for k in ("id", "family_id", "generator_id", "window", "achieved", "return", "drawdown", "win_rate", "segments")
    }
    if not daily_path.exists():
        if row["segments"] != 0 or row["return"] is not None:
            raise ValueError("unexplained absence of account curve")
        return {
            **result,
            "curve_present": False,
            "closed_segments": 0,
            "cost_projected_open_segments": 0,
            "mean_exposure": None,
            "invested_day_fraction": None,
            "holding_calendar_days_mean": None,
            "holding_calendar_days_max": None,
        }
    daily = pd.read_csv(daily_path).sort_values("trade_date", kind="mergesort")
    fills = pd.read_csv(fills_path)
    segments = pd.read_csv(segments_path)
    closed, open_count, partial_open = 0, 0, 0
    durations, rebuilt = [], []
    for code, group in fills.groupby("stock_code", sort=True):
        group = group.copy()
        group["sequence"] = np.arange(len(group))
        group["order_num"] = pd.to_numeric(group.order_id.astype(str).str.extract(r"(\d+)$", expand=False))
        group = group.sort_values(["trade_date", "order_num", "sequence"], kind="mergesort")
        quantity, basis, invested, proceeds, start = 0.0, 0.0, 0.0, 0.0, None
        for fill in group.itertuples():
            if fill.side == "buy":
                if quantity == 0:
                    start, invested, proceeds = pd.Timestamp(fill.trade_date), 0.0, 0.0
                quantity += fill.qty
                basis -= fill.cash_delta
                invested -= fill.cash_delta
            else:
                basis *= (quantity - fill.qty) / quantity
                quantity -= fill.qty
                proceeds += fill.cash_delta
                if abs(quantity) < 1e-8:
                    closed += 1
                    durations.append((pd.Timestamp(fill.trade_date) - start).days)
                    rebuilt.append(
                        {
                            "stock_code": code,
                            "买入日": start.strftime("%Y-%m-%d"),
                            "卖出日": pd.Timestamp(fill.trade_date).strftime("%Y-%m-%d"),
                            "盈亏": proceeds / invested - 1,
                        }
                    )
                    quantity, basis = 0.0, 0.0
        if quantity > 0:
            open_count += 1
            partial_open += int(proceeds > 0)
            durations.append((pd.Timestamp(daily.trade_date.iloc[-1]) - start).days)
            rebuilt.append(
                {
                    "stock_code": code,
                    "买入日": start.strftime("%Y-%m-%d"),
                    "卖出日": pd.Timestamp(group.trade_date.iloc[-1]).strftime("%Y-%m-%d"),
                    "盈亏": (proceeds + basis) / invested - 1,
                }
            )
    expected = (
        pd.DataFrame(rebuilt).sort_values(["买入日", "stock_code", "卖出日"], kind="mergesort").reset_index(drop=True)
    )
    if len(expected) != row["segments"] or len(segments) != len(expected):
        raise ValueError("cycle count disagrees with frozen summary")
    for key in ("stock_code", "买入日", "卖出日"):
        if expected[key].tolist() != segments[key].tolist():
            raise ValueError(f"cycle identity disagrees: {key}")
    np.testing.assert_allclose(expected["盈亏"], segments["盈亏"], atol=2e-15, rtol=1e-13)
    np.testing.assert_allclose((expected["盈亏"] > 0).mean(), row["win_rate"], atol=1e-15)
    exposure = daily.position_value / daily.equity
    return {
        **result,
        "curve_present": True,
        "closed_segments": closed,
        "cost_projected_open_segments": open_count,
        "open_segments_with_partial_sales": partial_open,
        "mean_exposure": float(exposure.mean()),
        "invested_day_fraction": float((daily.position_value > 0).mean()),
        "holding_calendar_days_mean": float(np.mean(durations)) if durations else None,
        "holding_calendar_days_max": max(durations) if durations else None,
        "days": len(daily),
        "fills": len(fills),
        "source_sha256": {p.name: sha256_file(p) for p in (daily_path, fills_path, segments_path)},
    }


def activity(root: Path, frame: pd.DataFrame):
    output = []
    for row in frame.loc[frame.input == "primary"].sort_values(["window", "id"]).to_dict("records"):
        if pd.isna(row["return"]):
            row["return"] = None
        folders = sorted(
            (root / "formal/outcomes/primary" / row["window"] / row["id"]).glob("run_*"),
            key=lambda x: str(x).casefold(),
        )
        output.append(activity_record(folders[-1], row))
    return output


def call_table(root: Path):
    rows = []
    for kind in ("generation", "judgments", "judgments_clarified"):
        for packet in sorted((root / "formal" / kind).glob("*/packet.json"), key=lambda x: str(x).casefold()):
            meta = read_json(packet)
            for result in sorted(packet.parent.glob("attempt_*/result.json"), key=lambda x: str(x).casefold()):
                run = read_json(result)
                events = run.get("diagnostic_events", [])
                rows.append(
                    {
                        "category": kind,
                        "job_id": meta["job_id"],
                        "attempt": result.parent.name,
                        "candidate_ids": meta.get("candidate_ids"),
                        "status": run["status"],
                        "started_at_utc": run["started_at_utc"],
                        "ended_at_utc": run["ended_at_utc"],
                        "elapsed_sec": run["elapsed_sec"],
                        "thread_start_sec": run.get("thread_start_sec"),
                        "turn_wall_sec": run.get("turn_wall_sec"),
                        "timed_out_recorded": run.get("timed_out"),
                        "error": run.get("error"),
                        "diagnostic_events": events,
                        "source_sha256": sha256_file(result),
                    }
                )
    return rows
