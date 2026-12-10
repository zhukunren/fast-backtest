"""Create a fixed pilot generation packet and lock packet-only judge inputs."""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study.common import content_hash, read_json, sha256_file, utc_now, write_json_new

EXECUTION = {
    "start": "20200101",
    "end": "20211231",
    "warmup_calendar_days": 250,
    "engine": "broker",
    "initial_capital_cny": 1000000.0,
    "portfolio_slots": [1, 2],
    "decision": "after_close",
    "buy": "next_open",
    "sell": "next_open",
    "commission_rate_each_side": 0.0003,
    "min_commission_cny": 5.0,
    "sell_stamp_duty": 0.001,
    "slippage_bps": 5.0,
    "max_position_fraction": 0.5,
    "terminal_policy": "mark_to_market_without_synthetic_liquidation",
    "joint_target": {"total_return_gte": 0.0, "max_drawdown_lte": 0.30, "completed_segment_win_rate_gte": 0.50},
    "context": "Eight static ChiNext stocks, real source-native daily OHLCV; corporate actions and PIT membership have not been independently reconstructed. This is a pilot historical search task, not a future-profit claim.",
}


def schema_candidates() -> dict[str, object]:
    candidate = {
        "type": "object",
        "properties": {
            "id": {"type": "string", "enum": ["p001", "p002", "p003", "p004"]},
            "hypothesis": {"type": "string"},
            "alternative": {"type": "string"},
            "feature_scope": {"type": "string", "enum": ["stock", "cross_section"]},
            "source_functions": {"type": "string"},
        },
        "required": ["id", "hypothesis", "alternative", "feature_scope", "source_functions"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"candidates": {"type": "array", "items": candidate, "minItems": 4, "maxItems": 4}},
        "required": ["candidates"],
        "additionalProperties": False,
    }


def generation_packet(output: Path) -> None:
    identities = sorted((output / "software").glob("*/paper_source_identity.json"), key=lambda p: str(p).casefold())
    if len(identities) != 1:
        raise ValueError("exactly one frozen software core is required")
    source = Path(read_json(identities[0])["source_root"])
    capabilities = (source / "strategies/templates/FRAMEWORK_CAPABILITIES.md").read_text(encoding="utf-8")
    prompt = (
        """You are the measured candidate generator in a new research pilot. Do not use tools, read files, browse, or run backtests. Only the information below may be used. Return the schema object, with no markdown.
Produce exactly four distinct deterministic price-volume rule strategies, IDs p001, p002, p003, p004, for the fixed execution contract below. These are proposals before any performance feedback, not claims of profitability. Choose your own causal hypotheses rather than merely renaming one formula. Briefly explain each hypothesis and one applicable alternative. All formulas and helpers must be self-contained in the candidate.
For each candidate return source_functions containing Python definitions of _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame and _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series,pd.Series,pd.DataFrame], plus optional pure helper functions. The host supplies imports pandas as pd and numpy as np. No other imports, I/O, network, exec/eval, framework modification, fitting or prediction models are allowed. Strategy metadata and wrappers are supplied by the harness.
The feature input is the full panel, stable-sorted by stock_code then trade_date with an aligned unique RangeIndex. Available columns are trade_date, stock_code, open, high, low, close, volume; optional providers are NOT supplied. Every rolling, shift, diff or pct_change over time must be grouped by stock_code. Preserve all input rows and original OHLCV. No future shifts, full-history statistics, backfill, or current-state hidden future data. Use at most 120 past bars for this pilot. For across-stock formulas declare cross_section, using the same trade_date. Choose scope honestly.
Features should return df.copy() with new columns. Compute all features and candidate_priority in the feature hook. The signal hook must only consume existing features, return aligned boolean buy and sell conditions plus out, and must NOT call the feature hook again. candidate_priority must be finite numeric (explicitly sanitize NaN and infinity); higher means higher same-day entry priority. Warmup rows stay present but should not buy. Do not implement cash, position state, fills, fees, stop-loss account state or NAV; the runtime owns them. Local row-level exits may use causal indicators. Avoid always-false placeholders and arbitrary date/stock-code branches.
"""
        + "\nFixed execution contract:\n"
        + json.dumps(EXECUTION, ensure_ascii=False, indent=2)
        + "\nComplete framework capability map (optional capabilities require supplied inputs):\n"
        + capabilities
    )
    write_json_new(
        output / "pilot" / "generation_packet.json",
        {
            "role": "pilot",
            "created_at_utc": utc_now(),
            "prompt": prompt,
            "schema": schema_candidates(),
            "execution": EXECUTION,
            "source_identity_sha256": sha256_file(identities[0]),
        },
    )
    print("Prepared four-candidate generation packet; no backtest results were accessed.")


def candidate_module(item: dict[str, object], *, role: str = "pilot") -> str:
    functions = str(item["source_functions"])
    tree = ast.parse(functions)
    if any(not isinstance(node, (ast.FunctionDef, ast.Expr, ast.Assign, ast.AnnAssign)) for node in tree.body):
        raise ValueError("only pure function definitions and constants are accepted")
    required = {"_compute_panel_features", "_compute_panel_signals"}
    if not required.issubset({node.name for node in tree.body if isinstance(node, ast.FunctionDef)}):
        raise ValueError("missing required hooks")
    if any(isinstance(node, (ast.Import, ast.ImportFrom)) for node in ast.walk(tree)):
        raise ValueError("candidate may not import additional modules")
    meta = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": item["feature_scope"],
        "name": f"q2_{role}_{item['id']}",
        "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        "sort_spec": ["-candidate_priority"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 2,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
        "board_index_codes": [],
        "risk_control": {"enable_nv": False, "enable_dd": False},
    }
    description = {
        "hypothesis": item["hypothesis"],
        "alternative": item["alternative"],
        "evidence_role": f"new {role} before return feedback",
    }
    if role == "formal":
        meta.update(
            {
                "hypothesis": item["hypothesis"],
                "universe_assumption": {"source": "frozen study input", "locked": True},
                "price_columns": ["pre_close"],
            }
        )
    return f'''"""New current-version paper {role} candidate, not a validated investment strategy."""
from __future__ import annotations
import numpy as np
import pandas as pd
from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, compute_feature_batch, compute_signal_batch
STRATEGY_META = {meta!r}
STRATEGY_SEMANTICS = {{"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}}
STRATEGY_DESCRIPTION = {description!r}
STRATEGY_LIMITS = {{}}

{functions}

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS
    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)
    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
'''


def lock_candidates(output: Path, generation: Path) -> None:
    answer = read_json(generation / "answer.json")
    candidates = sorted(answer["candidates"], key=lambda row: str(row["id"]).casefold())
    if [row["id"] for row in candidates] != ["p001", "p002", "p003", "p004"]:
        raise ValueError("candidate IDs must be unique and complete")
    locked = []
    directory = output / "pilot" / "candidates"
    directory.mkdir(parents=True, exist_ok=True)
    for item in candidates:
        source = candidate_module(item)
        compile(source, f"q2_pilot_{item['id']}.py", "exec")
        path = directory / f"q2_pilot_{item['id']}.py"
        with path.open("x", encoding="utf-8") as handle:
            handle.write(source)
        locked.append(
            {
                "id": item["id"],
                "source_path": str(path.resolve()),
                "source_sha256": sha256_file(path),
                "hypothesis": item["hypothesis"],
                "alternative": item["alternative"],
                "source": source,
            }
        )
    manifest = {
        "role": "pilot",
        "created_at_utc": utc_now(),
        "generation_answer_sha256": sha256_file(generation / "answer.json"),
        "execution": EXECUTION,
        "candidates": locked,
        "outcomes_observed": False,
    }
    write_json_new(output / "pilot" / "candidate_manifest.json", manifest)
    score_item = {
        "type": "object",
        "properties": {
            "id": {"type": "string", "enum": ["p001", "p002", "p003", "p004"]},
            "financial_plausibility": {"type": "number", "minimum": 0, "maximum": 100},
            "probability_positive_net_return": {"type": "number", "minimum": 0, "maximum": 1},
            "probability_joint_target": {"type": "number", "minimum": 0, "maximum": 1},
            "reason": {"type": "string"},
        },
        "required": [
            "id",
            "financial_plausibility",
            "probability_positive_net_return",
            "probability_joint_target",
            "reason",
        ],
        "additionalProperties": False,
    }
    judge_schema = {
        "type": "object",
        "properties": {"scores": {"type": "array", "items": score_item, "minItems": 4, "maxItems": 4}},
        "required": ["scores"],
        "additionalProperties": False,
    }
    visible = [{key: item[key] for key in ("id", "hypothesis", "alternative", "source")} for item in locked]
    prompt = (
        """You are an independent, packet-only pre-backtest judge in a research pilot. Use no tools, files, browsing, previous conversations, or execution. No return outcomes are provided. Assess the exact executable candidates against the fixed context below; do not modify them. Output the schema JSON only. Score financial plausibility from 0 to 100 based on the coherence and conditions of the economic mechanism, and separately estimate probabilities of positive net return and the joint historical target. Do not treat eloquent descriptions as evidence. Your uncertainty should reflect absent market outcomes. Do not claim to have run a backtest. Give a short reason per candidate.
"""
        + "\nExecution:\n"
        + json.dumps(EXECUTION, ensure_ascii=False, indent=2)
        + "\nCandidates:\n"
        + json.dumps(visible, ensure_ascii=False, indent=2)
    )
    write_json_new(
        output / "pilot" / "judgment_packet.json",
        {
            "role": "pilot",
            "created_at_utc": utc_now(),
            "candidate_manifest_hash": content_hash(manifest),
            "prompt": prompt,
            "schema": judge_schema,
        },
    )
    print("Locked four new programs and prepared a judge packet without outcomes.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("generation", "lock"))
    parser.add_argument("--output", type=Path, default=ROOT / "output/paper_q2_20261028")
    parser.add_argument("--generation", type=Path)
    args = parser.parse_args()
    if args.command == "generation":
        generation_packet(args.output.resolve())
    else:
        if args.generation is None:
            parser.error("--generation is required")
        lock_candidates(args.output.resolve(), args.generation.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
