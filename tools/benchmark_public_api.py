from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if SRC.is_dir() and str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jshs import Backtest, Broker, Strategy, __version__, load_prices  # noqa: E402

DEFAULT_SAMPLE_DATA = ROOT / "examples" / "sample_data" / "prices.csv"


class BenchmarkMomentumStrategy(Strategy):
    def trade_function(self, data: pd.DataFrame) -> pd.DataFrame:
        frame = data.copy()
        frame = frame.sort_values(["stock_code", "trade_date"], kind="mergesort")
        momentum = frame.groupby("stock_code")["close"].pct_change(2)
        frame["score"] = momentum.fillna(-1.0)
        frame["buy_signal"] = momentum > 0.02
        frame["sell_signal"] = momentum < -0.02
        return frame


def build_benchmark_data(sample_data: Path, *, repeat_factor: int) -> pd.DataFrame:
    if repeat_factor < 1:
        raise ValueError("repeat_factor must be at least 1")
    base = load_prices(sample_data)
    chunks: list[pd.DataFrame] = []
    for offset in range(repeat_factor):
        chunk = base.copy()
        chunk["trade_date"] = chunk["trade_date"] + pd.to_timedelta(offset * 1000, unit="D")
        chunks.append(chunk)
    return load_prices(pd.concat(chunks, ignore_index=True))


def run_benchmark(
    *,
    sample_data: Path = DEFAULT_SAMPLE_DATA,
    runs: int = 10,
    warmups: int = 2,
    repeat_factor: int = 20,
) -> dict[str, Any]:
    if runs < 1:
        raise ValueError("runs must be at least 1")
    if warmups < 0:
        raise ValueError("warmups must be non-negative")

    data = build_benchmark_data(sample_data, repeat_factor=repeat_factor)
    broker = Broker(cash=100_000.0, max_positions=2)
    strategy = BenchmarkMomentumStrategy()

    result = None
    for _ in range(warmups):
        result = Backtest(strategy=strategy, data=data, broker=broker).run()

    samples: list[float] = []
    for _ in range(runs):
        started_ns = time.perf_counter_ns()
        result = Backtest(strategy=strategy, data=data, broker=broker).run()
        samples.append((time.perf_counter_ns() - started_ns) / 1_000_000_000)

    median_sec = statistics.median(samples)
    assert result is not None
    return {
        "benchmark": "public_api_daily_backtest",
        "version": 1,
        "sample_data": str(sample_data.relative_to(ROOT) if sample_data.is_relative_to(ROOT) else sample_data),
        "rows": int(len(data)),
        "symbols": int(data["stock_code"].nunique()),
        "dates": int(data["trade_date"].nunique()),
        "repeat_factor": int(repeat_factor),
        "runs": int(runs),
        "warmups": int(warmups),
        "timings_sec": {
            "median": float(median_sec),
            "min": float(min(samples)),
            "max": float(max(samples)),
            "samples": [float(value) for value in samples],
        },
        "throughput_rows_per_sec": float(len(data) / median_sec) if median_sec > 0 else None,
        "result": {key: float(value) for key, value in result.summary().items()},
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "jshs": __version__,
            "numpy": np.__version__,
            "pandas": pd.__version__,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a deterministic local benchmark for the public jshs API.")
    parser.add_argument("--sample-data", type=Path, default=DEFAULT_SAMPLE_DATA)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--repeat-factor", type=int, default=20)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    payload = run_benchmark(
        sample_data=args.sample_data,
        runs=args.runs,
        warmups=args.warmups,
        repeat_factor=args.repeat_factor,
    )
    text = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)
    print(text)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
