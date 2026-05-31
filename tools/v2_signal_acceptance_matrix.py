"""Synthetic acceptance checks for V2-native panel signal strategy modules."""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Mapping

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
ENGINE_V2_SRC = ROOT / "projects" / "engine_v2" / "src"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ENGINE_V2_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_V2_SRC))

from ai.v2_signal_generator import validate_signal_strategy_code  # noqa: E402
from engine_v2.api.models import RunSpec  # noqa: E402
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar, UniverseInfo  # noqa: E402
from engine_v2.domain import ExecutionTiming, Frequency  # noqa: E402
from engine_v2.strategy.panel_signal_adapter import PanelSignalAdapter  # noqa: E402
from strategies.strategy_loader import import_strategy_module, load_strategy  # noqa: E402
from tools.v2_acceptance_support import iso_now, json_safe, write_json  # noqa: E402


DEFAULT_STRATEGY = "strategies.templates.v2_panel_strategy_template"
DEFAULT_JSON_OUT = ROOT / "output" / "tools" / "v2_signal_acceptance_matrix.json"


def run_signal_acceptance_matrix(*, strategy: str = DEFAULT_STRATEGY) -> dict[str, Any]:
    cases = [_run_case(strategy=strategy, case_id="ma_cross_volume_rank")]
    summary = _summarize_cases(cases)
    return {
        "artifact_type": "v2_signal_acceptance_matrix",
        "schema_version": 1,
        "generated_at": iso_now(),
        "strategy": str(strategy),
        "summary": summary,
        "cases": cases,
    }


def matrix_exit_code(summary: Mapping[str, Any]) -> int:
    return 1 if int(summary.get("failed", 0) or 0) > 0 else 0


def _run_case(*, strategy: str, case_id: str) -> dict[str, Any]:
    try:
        module = import_strategy_module(str(strategy))
        source_path = Path(getattr(module, "__file__", "") or "")
        if source_path.is_file():
            validate_signal_strategy_code(source_path.read_text(encoding="utf-8"))
        strategy_obj = load_strategy(str(strategy), engine="v2")
        run_spec = _make_run_spec()
        market_data = _make_market_data()
        adapter = PanelSignalAdapter(strategy=strategy_obj)
        intents = adapter.generate_intents(run_spec=run_spec, market_data=market_data)
        issues = _validate_intents(intents)
        status = "completed" if not issues else "failed"
        side_counts: dict[str, int] = {}
        for intent in intents:
            side = _side_text(intent.side)
            side_counts[side] = side_counts.get(side, 0) + 1
        return {
            "case_id": case_id,
            "status": status,
            "issues": issues,
            "intent_count": len(intents),
            "side_counts": side_counts,
            "first_intents": [
                {
                    "trade_date": intent.trade_date,
                    "symbol": intent.symbol,
                    "side": _side_text(intent.side),
                    "score": intent.score,
                }
                for intent in intents[:10]
            ],
        }
    except Exception as exc:
        return {
            "case_id": case_id,
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc),
            "traceback_tail": "\n".join(traceback.format_exc().splitlines()[-20:]),
        }


def _summarize_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    completed = sum(1 for case in cases if case.get("status") == "completed")
    failed = len(cases) - completed
    return {
        "case_count": len(cases),
        "completed": completed,
        "failed": failed,
        "total_intents": sum(int(case.get("intent_count", 0) or 0) for case in cases),
    }


def _validate_intents(intents: tuple[Any, ...]) -> list[str]:
    issues: list[str] = []
    if not intents:
        issues.append("no_intents")
        return issues
    previous: tuple[str, str] | None = None
    for intent in intents:
        key = (str(intent.trade_date), str(intent.symbol))
        if previous is not None and key < previous:
            issues.append("intents_not_sorted_by_trade_date_symbol")
            break
        previous = key
        try:
            score = float(intent.score)
        except (TypeError, ValueError):
            issues.append("non_numeric_score")
            break
        if pd.isna(score):
            issues.append("nan_score")
            break
    return issues


def _side_text(value: Any) -> str:
    raw = getattr(value, "value", value)
    return str(raw)


def _make_run_spec() -> RunSpec:
    return RunSpec(
        start_date="2024-01-01",
        end_date="2024-01-12",
        universe=("AAA.SZ", "BBB.SZ", "CCC.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=1_000_000.0,
    )


def _make_market_data() -> MarketDataBundle:
    dates = pd.date_range("2024-01-01", periods=12, freq="D")
    frames: dict[str, pd.DataFrame] = {}
    for index, symbol in enumerate(("AAA.SZ", "BBB.SZ", "CCC.SZ")):
        base = 10.0 + index
        close = [base + step * (0.35 if symbol != "CCC.SZ" else -0.10) for step in range(len(dates))]
        if symbol == "BBB.SZ":
            close = [base + step * 0.20 for step in range(len(dates))]
        frames[symbol] = pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": symbol,
                "open": [value - 0.05 for value in close],
                "high": [value + 0.15 for value in close],
                "low": [value - 0.20 for value in close],
                "close": close,
                "volume": [30_000 - index * 5_000 + step * 1_000 for step in range(len(dates))],
            }
        )
    panel = pd.concat([frames[symbol] for symbol in sorted(frames, key=str.casefold)], ignore_index=True)
    return MarketDataBundle(
        prices=PricePanel(frames=frames),
        calendar=TradingCalendar(tuple(day.strftime("%Y-%m-%d") for day in dates)),
        universe_info=UniverseInfo(symbols=tuple(sorted(frames, key=str.casefold)), metadata={"price_panel": panel}),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run synthetic acceptance checks for a V2-native signal strategy.")
    parser.add_argument("--strategy", default=DEFAULT_STRATEGY, help="V2-native signal strategy module/path.")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT, help="JSON report path.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = run_signal_acceptance_matrix(strategy=str(args.strategy))
    write_json(Path(args.json_out), json_safe(payload))
    print(f"[v2-signal-acceptance] report={args.json_out}")
    print(json.dumps(payload["summary"], ensure_ascii=True, sort_keys=True))
    return matrix_exit_code(payload["summary"])


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["run_signal_acceptance_matrix", "matrix_exit_code"]
