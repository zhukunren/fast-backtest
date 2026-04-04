import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from tests_support import temporary_env

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.signal.processor import run_signal_pipeline
from core.exceptions import SignalExtractionError


pytestmark = pytest.mark.integration


class DummyStrategy:
    STRATEGY_META = {
        "sort_spec": [("score", False)],
        "portfolio_num_j": 1,
        "portfolio_num_i": 2,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }


@contextmanager
def _with_test_env():
    with temporary_env({"FAST_PIPELINE": "1"}):
        yield


def main():
    strategy = DummyStrategy()
    trade_days = [pd.Timestamp("2024-01-02")]

    with _with_test_env():
        with patch("backtest.signal.processor.get_trade_days", return_value=trade_days):
            try:
                from config import get_config
                from core.strategy_spec import get_strategy_spec

                cfg = get_config()
                spec = get_strategy_spec(module=strategy)
                run_signal_pipeline(
                                signal_frames={},
                    return_data=True,
                    cfg=cfg,
                    spec=spec,
                )
            except SignalExtractionError:
                print("[OK] no_signals fast_pipeline")
                return

    raise AssertionError("expected SignalExtractionError for empty signal_data_dict")


def test_no_signals_fast_pipeline():
    main()


if __name__ == "__main__":
    main()
