"""Small token-free benchmark for the candidate quantitative runtime.

The command reports candidate measurements only.  It never creates or
updates a canonical baseline, which remains an S0/release operation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools._support import bootstrap_checkout

bootstrap_checkout()

from factor_runtime import FactorDefinition, FactorEvaluationSpec, FactorEvaluator
from quant_runtime.contracts import RunContract
from quant_runtime.features import FeatureGraph
from quant_runtime.labels import LabelCompiler, LabelGraph, TradingCalendar
from quant_runtime.planning import FeatureCompiler
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef
from quant_runtime.universe import StaticSnapshotUniverseProvider


def _fixture(stocks: int, dates: int) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    if stocks < 2 or dates < 3:
        raise ValueError("stocks must be at least 2 and dates at least 3")
    calendar = pd.date_range("2024-01-01", periods=dates, freq="D")
    rows: list[dict[str, object]] = []
    for asset in range(stocks):
        code = f"S{asset:05d}"
        price = 10.0 + asset
        for date_id, date in enumerate(calendar):
            price *= 1.0 + 0.0005 * ((asset % 7) - 3) + 0.001 * ((date_id % 5) - 2)
            rows.append({"stock_code": code, "trade_date": date, "close": price, "volume": 1000.0 + asset})
    return pd.DataFrame(rows), calendar


def run_candidate(*, stocks: int, dates: int, horizons: tuple[int, ...]) -> dict[str, Any]:
    panel, calendar_values = _fixture(stocks, dates)
    started = time.perf_counter()
    initial = RowSpace.from_frame(panel, trading_dates=calendar_values)
    universe = StaticSnapshotUniverseProvider(initial.stock_codes).resolve(initial)
    row_space = RowSpace.from_frame(panel, trading_dates=calendar_values, universe_mask=universe.mask).with_horizons(
        horizons
    )
    base = BaseColumnStore(row_space)
    canonical = panel.sort_values(["stock_code", "trade_date"], kind="mergesort")
    close = BaseRef("close")
    base.register(close, canonical["close"].to_numpy())
    base.seal()
    graph = FeatureGraph()
    factor_ref = graph.add("pct_change", (close,), output_name="factor_value", params={"periods": 1}, lookback=1)
    feature_plan = FeatureCompiler().compile(graph)
    feature_store = feature_plan.execute(base)
    label_graph = LabelGraph()
    label_refs = {
        horizon: label_graph.add_forward_return(
            close, horizon=horizon, output_name=f"forward_return_{horizon}", node_id=f"forward_return_{horizon}"
        )
        for horizon in horizons
    }
    labels = (
        LabelCompiler()
        .compile(label_graph)
        .execute(base, row_space=row_space, calendar=TradingCalendar.from_values(calendar_values))
    )
    definition = FactorDefinition(
        name="benchmark_factor",
        primary=factor_ref,
        evaluation=FactorEvaluationSpec(horizons=horizons, quantiles=5, minimum_breadth=5),
    )
    contract = RunContract(
        dataset_id="synthetic-quant-runtime",
        dataset_content_hash=hashlib.sha256(canonical.to_csv(index=False).encode("utf-8")).hexdigest(),
        horizons=horizons,
        quantiles=5,
        minimum_breadth=5,
        feature_graph_hash=feature_plan.graph_hash,
        universe=universe.evidence,
    )
    result = FactorEvaluator().evaluate(
        definition=definition,
        feature_store=feature_store,
        label_store=labels,
        row_space=row_space,
        label_refs_by_horizon=label_refs,
        run_contract=contract,
    )
    elapsed = time.perf_counter() - started
    return {
        "rows": row_space.n_rows,
        "stocks": row_space.n_assets,
        "dates": row_space.n_dates,
        "horizons": list(horizons),
        "elapsed_sec": elapsed,
        "result_digest": hashlib.sha256(
            json.dumps(result.to_dict(), ensure_ascii=True, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest(),
        "classification": result.classification,
        "feature_graph_hash": feature_plan.graph_hash,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark the candidate quant runtime without changing baselines.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    paired = subparsers.add_parser("paired")
    paired.add_argument("--repeat", type=int, default=1)
    paired.add_argument("--stocks", type=int, default=50)
    paired.add_argument("--dates", type=int, default=100)
    paired.add_argument("--horizons", default="1,5,10,20")
    paired.add_argument("--json-out", default="")
    args = parser.parse_args(argv)
    if args.repeat <= 0:
        parser.error("--repeat must be positive")
    horizons = tuple(sorted({int(item.strip()) for item in args.horizons.split(",") if item.strip()}))
    if not horizons or any(item <= 0 for item in horizons):
        parser.error("--horizons must contain positive integers")
    samples = [run_candidate(stocks=args.stocks, dates=args.dates, horizons=horizons) for _ in range(args.repeat)]
    payload = {
        "schema_version": "quant-runtime-benchmark-v1",
        "status": "candidate_only",
        "baseline_updated": False,
        "workload": {"stocks": args.stocks, "dates": args.dates, "horizons": list(horizons), "repeat": args.repeat},
        "samples": samples,
        "digest_stable": len({sample["result_digest"] for sample in samples}) == 1,
    }
    rendered = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True, default=str)
    print(rendered)
    if args.json_out:
        output = Path(args.json_out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered + "\n", encoding="utf-8")
    return 0 if payload["digest_stable"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
