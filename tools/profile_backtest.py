from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _warm_offline_smoke_imports() -> None:
    # Keep the structured timer focused on the backtest path itself
    # rather than one-time import cost from the runner stack.
    from backtest.portfolio_runner import run_portfolio_backtest_result  # noqa: F401
    from config import get_config  # noqa: F401
    from core.execution_policy import get_execution_policy  # noqa: F401
    from core.runtime_reset import reset_runtime_state  # noqa: F401
    from core.strategy_spec import get_strategy_risk_config, get_strategy_spec  # noqa: F401
    from strategies import load_strategy  # noqa: F401


def _profile_offline_smoke() -> dict[str, object]:
    from tests_support.offline_smoke_support import run_offline_smoke_backtest

    # Keep the structured inner timer focused on the backtest path itself
    # rather than the one-time pandas/numpy import stack used by the runner.
    import pandas  # noqa: F401
    _warm_offline_smoke_imports()

    started = perf_counter()
    run = run_offline_smoke_backtest(profile_timing=True)
    elapsed = perf_counter() - started
    result = run.result
    stage_timings = {}
    if hasattr(result, "stage_timings_or_empty"):
        stage_timings = result.stage_timings_or_empty()
    elif isinstance(getattr(result, "stage_timings_sec", None), dict):
        stage_timings = {
            str(name): float(value)
            for name, value in sorted(getattr(result, "stage_timings_sec").items())
        }

    return {
        "case": "offline_smoke",
        "elapsed_sec": float(elapsed),
        "duration_sec": float(getattr(result, "duration_sec", 0.0) or 0.0),
        "signal_stock_count": int(getattr(result, "signal_stock_count", 0) or 0),
        "final_net_value": (
            None
            if getattr(result, "final_net_value", None) is None
            else float(getattr(result, "final_net_value"))
        ),
        "stage_timings_sec": stage_timings,
    }


def _run_case(case: str) -> dict[str, object]:
    normalized = str(case or "").strip().lower()
    if normalized == "offline_smoke":
        return _profile_offline_smoke()
    raise ValueError(f"unsupported profile case: {case!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Profile structured backtest cases.")
    parser.add_argument(
        "--case",
        default="offline_smoke",
        help="Profile case name. Currently supports: offline_smoke",
    )
    parser.add_argument(
        "--json-out",
        default="",
        help="Optional JSON output path.",
    )
    args = parser.parse_args(argv)

    payload = _run_case(args.case)
    output = json.dumps(payload, ensure_ascii=True, indent=2)
    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output, encoding="utf-8")
        print(f"[OK] profile written: {out_path}")
    else:
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
