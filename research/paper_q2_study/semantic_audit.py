"""Quantify label changes for every frozen primary outcome, including negatives."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.analyze_formal import screening_endpoint
from tools.paper_q2_study.common import content_hash, read_json, sha256_file
from tools.paper_q2_study.label_semantics import label_summary, reconstruct_cycles

MODES = ("cost_projection", "market_mark", "closed_only")


def audit(root: Path):
    original = read_json(root / "formal/analysis/results.json")
    frame = pd.DataFrame(original["candidate_records"])
    frame = frame.loc[frame.input == "primary"].sort_values(["window", "id"]).reset_index(drop=True)
    cycle_rows, label_rows, marks, identities = [], [], [], {}
    for row in frame.to_dict("records"):
        folder = root / "formal/outcomes/primary" / row["window"] / row["id"]
        measurements = sorted(folder.glob("run_*/measurement.json"), key=lambda p: str(p).casefold())
        selected = [p for p in measurements if read_json(p)["status"] == "completed"]
        if len(selected) != 1:
            raise ValueError("expected exactly one valid frozen financial outcome")
        folder = selected[0].parent
        payload_path = folder / "financial_payload.json"
        payload = read_json(payload_path)
        measurement = read_json(selected[0])
        relative_measurement = selected[0].relative_to(root).as_posix()
        if sha256_file(selected[0]) != original["measurement_hashes"][relative_measurement]:
            raise ValueError("frozen measurement identity changed")
        if content_hash(payload) != measurement["financial_digest"]:
            raise ValueError("financial ledger differs from its measured digest")
        identities[payload_path.relative_to(root).as_posix()] = sha256_file(payload_path)
        fill_data = payload["fills_df"]
        fills = (
            pd.DataFrame(fill_data["rows"], columns=fill_data["columns"]) if fill_data is not None else pd.DataFrame()
        )
        snapshots = payload["daily_position_snapshots"]
        if not snapshots:
            if row["segments"] != 0 or pd.notna(row["return"]):
                raise ValueError("unexpected missing terminal snapshot")
            terminal, date = {}, None
        else:
            last = snapshots[-1]
            terminal, date = {x["stock_code"]: x for x in last["positions"]}, last["trade_date"]
            daily = pd.DataFrame(
                payload["daily_state_df"]["rows"], columns=payload["daily_state_df"]["columns"]
            ).sort_values("trade_date", kind="mergesort")
            if pd.Timestamp(date) != pd.Timestamp(daily.trade_date.iloc[-1]):
                raise ValueError("terminal snapshot/date mismatch")
            market_value = sum(float(x["qty"]) * float(x["close"]) for x in terminal.values())
            np.testing.assert_allclose(market_value, daily.position_value.iloc[-1], rtol=1e-12, atol=1e-8)
            np.testing.assert_allclose(
                float(daily.cash.iloc[-1]) + market_value, daily.equity.iloc[-1], rtol=1e-12, atol=1e-8
            )
            for code, mark in sorted(terminal.items()):
                marks.append(
                    {
                        "id": row["id"],
                        "window": row["window"],
                        "stock_code": code,
                        "trade_date": date,
                        "qty": mark["qty"],
                        "account_mark_close": mark["close"],
                        "current_quote_valid": mark.get("current_quote_valid"),
                        "financial_payload_sha256": identities[payload_path.relative_to(root).as_posix()],
                    }
                )
        cycles = reconstruct_cycles(fills, terminal, date)
        segment_data = payload["trade_segments_df"]
        expected = (
            pd.DataFrame(segment_data["rows"], columns=segment_data["columns"])
            if segment_data is not None
            else pd.DataFrame()
        )
        if len(cycles) != len(expected):
            raise ValueError("reconstructed cycle count differs from the original")
        if cycles:
            np.testing.assert_allclose(
                [x["cost_projected_return"] for x in cycles], expected["盈亏"], rtol=1e-13, atol=2e-15
            )
        for cycle in cycles:
            cycle_rows.append({"id": row["id"], "window": row["window"], **cycle})
        returned = None if pd.isna(row["return"]) else float(row["return"])
        drawdown = None if pd.isna(row["drawdown"]) else float(row["drawdown"])
        for mode in MODES:
            label = label_summary(cycles, returned, drawdown, mode=mode)
            if mode == "cost_projection":
                assert label["achieved"] == row["achieved"]
                assert label["segments"] == row["segments"]
                np.testing.assert_allclose(label["win_rate"], row["win_rate"], atol=1e-15)
            label_rows.append(
                {
                    "id": row["id"],
                    "window": row["window"],
                    "family_id": row["family_id"],
                    "generator_id": row["generator_id"],
                    "original_achieved": row["achieved"],
                    "original_active_achieved": row["active_achieved"],
                    "return": returned,
                    "drawdown": drawdown,
                    "closed_cycles": sum(x["closed"] for x in cycles),
                    "residual_cycles": sum(not x["closed"] for x in cycles),
                    **label,
                }
            )
    labels = pd.DataFrame(label_rows)
    transitions, screening, component_changes = [], [], []
    base = labels.loc[labels["mode"] == "cost_projection"].set_index(["id", "window"])
    for mode in MODES:
        changed = labels.loc[labels["mode"] == mode]
        indexed = changed.set_index(["id", "window"])
        differences = (indexed.win_rate - base.win_rate).abs() > 1e-12
        threshold_changes = indexed.win_rate.ge(0.50) != base.win_rate.ge(0.50)
        component_changes.append(
            {
                "mode": mode,
                "win_rate_values_changed": int(differences.sum()),
                "win_rate_threshold_changed": int(threshold_changes.sum()),
                "affected_values": [
                    {
                        "id": key[0],
                        "window": key[1],
                        "original_win_rate": float(base.loc[key, "win_rate"]),
                        "new_win_rate": float(indexed.loc[key, "win_rate"]),
                    }
                    for key in indexed.index[differences]
                ],
            }
        )
        for window, data in changed.groupby("window", sort=True):
            for endpoint in ("achieved", "active_achieved"):
                before = data["original_" + endpoint].astype(bool)
                after = data[endpoint].astype(bool)
                transitions.append(
                    {
                        "mode": mode,
                        "window": window,
                        "endpoint": endpoint,
                        "n": len(data),
                        "original_positive": int(before.sum()),
                        "new_positive": int(after.sum()),
                        "negative_to_positive": data.loc[~before & after, "id"].tolist(),
                        "positive_to_negative": data.loc[before & ~after, "id"].tolist(),
                        "unchanged": int((before == after).sum()),
                    }
                )
        for kind in ("original", "clarified"):
            for judge in ("astra", "sol"):
                for endpoint in ("achieved", "active_achieved"):
                    data = frame.drop(columns=["achieved"]).merge(
                        changed[["id", "window", endpoint]].rename(columns={endpoint: "achieved"}),
                        on=["id", "window"],
                        validate="one_to_one",
                    )
                    screening.append(
                        {
                            "mode": mode,
                            "judgment": kind,
                            "judge": judge,
                            "endpoint": endpoint,
                            **screening_endpoint(data, f"{kind}_{judge}_joint"),
                        }
                    )
    return (
        {
            "schema_version": 1,
            "role": "post_hoc_label_definition_impact_audit",
            "original_analysis_sha256": sha256_file(root / "formal/analysis/results.json"),
            "frozen_primary_unchanged": True,
            "n_outcomes": len(frame),
            "terminal_mark_source": "actual final daily_position_snapshots.close; validated against aggregate account market value and equity",
            "liquidation_fees_added": False,
            "closed_only_definition": "win rate counts fully exited cycles only; portfolio market-valued return and drawdown remain unchanged; zero closed cycles implies zero win rate",
            "transitions": transitions,
            "component_changes": component_changes,
            "screening": screening,
            "financial_payload_sha256": identities,
            "implementation_sha256": {
                name: sha256_file(Path(__file__).with_name(name))
                for name in ("label_semantics.py", "semantic_audit.py")
            },
        },
        labels,
        pd.DataFrame(cycle_rows),
        pd.DataFrame(marks),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT / "output/paper_q2_20261028")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or args.root / "semantic_audit_20261030"
    output.mkdir(parents=True, exist_ok=True)
    result, labels, cycles, marks = audit(args.root)
    labels.to_csv(output / "labels.csv", index=False)
    cycles.to_csv(output / "cycle_returns.csv", index=False)
    marks.to_csv(output / "terminal_account_marks.csv", index=False)
    (output / "label_impact.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "n_outcomes": result["n_outcomes"],
                "transitions": [x for x in result["transitions"] if x["endpoint"] == "achieved"],
                "primary_score_lift": [
                    x
                    for x in result["screening"]
                    if x["judgment"] == "original" and x["judge"] == "astra" and x["endpoint"] == "achieved"
                ],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
