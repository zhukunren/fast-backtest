"""Instrument the unchanged native benchmark adapter in a new exploratory series."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.paper_q2_study import benchmark_worker as original


def instrument(factory, *, backtrader=False):
    def create(*args, **kwargs):
        latest_run = {}
        if backtrader:
            import backtrader as bt

            native_run = bt.Cerebro.run

            def measured_native(self, *run_args, **run_kwargs):
                wall, cpu = time.perf_counter(), time.process_time()
                value = native_run(self, *run_args, **run_kwargs)
                latest_run.update(
                    native_run_wall_sec=time.perf_counter() - wall, native_run_cpu_sec=time.process_time() - cpu
                )
                return value

            bt.Cerebro.run = measured_native
        evaluate = factory(*args, **kwargs)

        def measured(period, label):
            wall, cpu = time.perf_counter(), time.process_time()
            value, stages = evaluate(period, label)
            wall_sec, cpu_sec = time.perf_counter() - wall, time.process_time() - cpu
            extras = {"instrumented_total_wall_sec": wall_sec, "process_cpu_sec": cpu_sec}
            if backtrader:
                extras.update(latest_run)
                extras["adapter_other_wall_sec"] = wall_sec - latest_run["native_run_wall_sec"]
            return value, {**stages, **extras}

        return measured

    return create


def main():
    original.production = instrument(original.production)
    original.backtrader_adapter = instrument(original.backtrader_adapter, backtrader=True)
    original.vectorbt_adapter = instrument(original.vectorbt_adapter)
    code = original.main()
    folder = Path(sys.argv[sys.argv.index("--output") + 1])
    target = folder / "measurement.json"
    result = json.loads(target.read_text(encoding="utf-8"))
    result["revision_wrapper_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    result["role"] = "post_hoc_randomized_order_timing_diagnostic"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
