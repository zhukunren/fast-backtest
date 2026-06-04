from __future__ import annotations

import shutil
import sys
import textwrap
from pathlib import Path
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


WORKED_EXAMPLE_NAME = "demo_alpha"
WORKED_EXAMPLE_MODULE = build_generated_module_name(WORKED_EXAMPLE_NAME)
WORKED_EXAMPLE_START = "20250102"
WORKED_EXAMPLE_END = "20250331"


def _worked_example_source() -> str:
    return textwrap.dedent(
        """
        from __future__ import annotations

        import pandas as pd

        from strategy_library.builtin.common import finalize_signals, preprocess_ohlcv
        from strategies.factory import create_strategy_class
        from strategies.validation import validate_sort_spec_columns

        STRATEGY_META = {
            "top_n": 1,
            "sort_spec": ["-score"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }


        def trade_function(df: pd.DataFrame) -> pd.DataFrame:
            df = preprocess_ohlcv(df)

            buy_cond = pd.Series(False, index=df.index)
            sell_cond = pd.Series(False, index=df.index)

            for start in range(0, len(df), 12):
                if start < len(df):
                    buy_cond.iloc[start] = True
                exit_idx = min(start + 6, len(df) - 1)
                if exit_idx >= 0:
                    sell_cond.iloc[exit_idx] = True

            df["score"] = 1.0
            df = finalize_signals(df, buy_cond, sell_cond)
            validate_sort_spec_columns(df, STRATEGY_META.get("sort_spec"))
            return df


        Strategy = create_strategy_class(
            trade_function=trade_function,
            strategy_meta=STRATEGY_META,
        )
        """
    ).strip() + "\n"


def _write_worked_example_strategy(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_worked_example_source(), encoding="utf-8")


def run_worked_example() -> dict[str, object]:
    scaffold = scaffold_strategy_module(
        WORKED_EXAMPLE_NAME,
        template_name="basic",
        overwrite=True,
    )
    strategy_path = module_to_path(scaffold["module"])
    _write_worked_example_strategy(strategy_path)

    sample_dir = resolve_tmp_root() / f"openclaw_worked_example_{uuid4().hex}"
    sample_dir.mkdir(parents=True, exist_ok=False)
    try:
        prepare_sample_data(sample_dir)
        with with_test_env(sample_dir, profile_timing=True):
            validation = run_validation(WORKED_EXAMPLE_MODULE)
            backtest = run_backtest(
                WORKED_EXAMPLE_MODULE,
                start_time=WORKED_EXAMPLE_START,
                end_time=WORKED_EXAMPLE_END,
            )
    finally:
        shutil.rmtree(sample_dir, ignore_errors=True)

    return {
        "ok": bool(backtest.get("ok")),
        "example_name": WORKED_EXAMPLE_NAME,
        "module": WORKED_EXAMPLE_MODULE,
        "strategy_path": str(strategy_path),
        "scaffold": scaffold,
        "validation": validation,
        "backtest": backtest,
        "note": (
            "The worked example proves the generate-edit-backtest loop. "
            "Validation may still return REJECT because the offline smoke fixture is a single-stock fixture "
            "while the promotion gates are intentionally stricter."
        ),
    }


def main() -> int:
    result = run_worked_example()
    emit_json(result)
    return 0 if bool(result.get("backtest", {}).get("ok")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
