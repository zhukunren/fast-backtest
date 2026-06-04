from __future__ import annotations

import contextlib
import shutil
import sys
import textwrap
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.openclaw.runtime import (
    build_generated_module_name,
    emit_json,
    module_to_path,
    run_backtest,
    run_validation,
    scaffold_strategy_module,
)
from tests_support.offline_smoke_support import prepare_sample_data, resolve_tmp_root, with_test_env


DEFAULT_START_TIME = "20250102"
DEFAULT_END_TIME = "20250331"

CANDIDATE_SPECS: tuple[dict[str, Any], ...] = (
    {"slug": "fast_exit", "entry_step": 10, "hold_days": 4, "phase": 0},
    {"slug": "balanced", "entry_step": 12, "hold_days": 6, "phase": 0},
    {"slug": "slow_exit", "entry_step": 15, "hold_days": 8, "phase": 2},
)


def _candidate_strategy_name(spec: dict[str, Any]) -> str:
    return f"batch_{str(spec['slug']).strip().lower()}"


def _candidate_source(spec: dict[str, Any]) -> str:
    strategy_name = _candidate_strategy_name(spec)
    entry_step = int(spec["entry_step"])
    hold_days = int(spec["hold_days"])
    phase = int(spec.get("phase", 0))
    return textwrap.dedent(
        f"""
        from __future__ import annotations

        import pandas as pd

        from strategy_library.builtin.common import finalize_signals, preprocess_ohlcv
        from strategies.factory import create_strategy_class
        from strategies.validation import validate_sort_spec_columns

        STRATEGY_META = {{
            "top_n": 1,
            "sort_spec": ["-score"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }}

        ENTRY_STEP = {entry_step}
        HOLD_DAYS = {hold_days}
        PHASE = {phase}


        def trade_function(df: pd.DataFrame) -> pd.DataFrame:
            df = preprocess_ohlcv(df)
            buy_cond = pd.Series(False, index=df.index)
            sell_cond = pd.Series(False, index=df.index)

            for start in range(PHASE, len(df), ENTRY_STEP):
                if start < len(df):
                    buy_cond.iloc[start] = True
                exit_idx = min(start + HOLD_DAYS, len(df) - 1)
                if exit_idx >= 0:
                    sell_cond.iloc[exit_idx] = True

            df["score"] = 1.0
            df = finalize_signals(df, buy_cond, sell_cond)
            validate_sort_spec_columns(df, STRATEGY_META.get("sort_spec"))
            return df


        Strategy = create_strategy_class(
            trade_function=trade_function,
            strategy_meta=STRATEGY_META,
            class_name="Strategy",
        )
        """
    ).strip() + "\n"


def _write_candidate_module(path: Path, spec: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_candidate_source(spec), encoding="utf-8")


def _candidate_record(
    *,
    spec: dict[str, Any],
    module_name: str,
    strategy_path: Path,
    validation: dict[str, Any],
    backtest: dict[str, Any],
) -> dict[str, Any]:
    return {
        "slug": str(spec["slug"]),
        "module": module_name,
        "strategy_path": str(strategy_path),
        "entry_step": int(spec["entry_step"]),
        "hold_days": int(spec["hold_days"]),
        "phase": int(spec.get("phase", 0)),
        "validation": validation,
        "backtest": backtest,
    }


def _ranking_key(item: dict[str, Any]) -> tuple[int, float]:
    backtest = item.get("backtest") or {}
    ok = 1 if bool(backtest.get("ok")) else 0
    final_net_value = float(backtest.get("final_net_value") or 0.0)
    return ok, final_net_value


def _scaffold_candidates() -> list[tuple[dict[str, Any], dict[str, Any], Path]]:
    candidates: list[tuple[dict[str, Any], dict[str, Any], Path]] = []
    for spec in CANDIDATE_SPECS:
        scaffold = scaffold_strategy_module(
            _candidate_strategy_name(spec),
            template_name="basic",
            overwrite=True,
        )
        strategy_path = module_to_path(scaffold["module"])
        _write_candidate_module(strategy_path, spec)
        candidates.append((spec, scaffold, strategy_path))
    return candidates


def run_batch_candidate_example(
    *,
    start_time: str = DEFAULT_START_TIME,
    end_time: str = DEFAULT_END_TIME,
    keep_generated: bool = False,
) -> dict[str, Any]:
    candidates = _scaffold_candidates()
    created_paths = [strategy_path for _, _, strategy_path in candidates]

    sample_dir = resolve_tmp_root() / f"openclaw_batch_{uuid4().hex}"
    sample_dir.mkdir(parents=True, exist_ok=False)
    try:
        prepare_sample_data(sample_dir)
        results: list[dict[str, Any]] = []
        with with_test_env(sample_dir, profile_timing=True):
            for spec, scaffold, strategy_path in candidates:
                module_name = str(scaffold["module"])
                validation = run_validation(module_name)
                backtest = run_backtest(
                    module_name,
                    start_time=start_time,
                    end_time=end_time,
                )
                results.append(
                    _candidate_record(
                        spec=spec,
                        module_name=module_name,
                        strategy_path=strategy_path,
                        validation=validation,
                        backtest=backtest,
                    )
                )
    finally:
        shutil.rmtree(sample_dir, ignore_errors=True)
        if not keep_generated:
            for strategy_path in created_paths:
                with contextlib.suppress(FileNotFoundError):
                    strategy_path.unlink()

    ranked = sorted(results, key=_ranking_key, reverse=True)
    for rank, item in enumerate(ranked, start=1):
        item["rank"] = rank

    winner = ranked[0] if ranked else None
    return {
        "ok": bool(winner and winner.get("backtest", {}).get("ok")),
        "start_time": str(start_time),
        "end_time": str(end_time),
        "candidate_count": len(ranked),
        "generated_kept": bool(keep_generated),
        "winner": winner,
        "candidates": ranked,
        "note": (
            "This is a batch exploration example. Validation payloads are preserved for each candidate, "
            "but ranking is based on successful backtest completion and final_net_value."
        ),
    }


def main() -> int:
    result = run_batch_candidate_example()
    emit_json(result)
    return 0 if bool(result.get("ok")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
