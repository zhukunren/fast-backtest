from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from strategies import load_strategy


def test_load_strategy_rejects_function_only_module(tmp_path: Path) -> None:
    strategy_path = tmp_path / "function_only_strategy.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "STRATEGY_META = {\n"
        "    'sort_spec': ['-score'],\n"
        "    'portfolio_num_j': 1,\n"
        "    'portfolio_num_i': 1,\n"
        "}\n\n"
        "def trade_function(df: pd.DataFrame) -> pd.DataFrame:\n"
        "    return df.assign(score=1.0)\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"class Strategy\(BaseStrategy\)"):
        load_strategy(str(strategy_path))


def test_load_strategy_accepts_helper_exported_strategy_class(tmp_path: Path) -> None:
    strategy_path = tmp_path / "helper_strategy.py"
    strategy_path.write_text(
        "from __future__ import annotations\n\n"
        "import pandas as pd\n\n"
        "from strategies.factory import create_strategy_class\n\n"
        "STRATEGY_META = {\n"
        "    'sort_spec': ['-score'],\n"
        "    'portfolio_num_j': 1,\n"
        "    'portfolio_num_i': 1,\n"
        "}\n\n"
        "def build_time_ok(stock_code: str) -> pd.DataFrame:\n"
        "    return pd.DataFrame({'trade_date': pd.to_datetime(['2024-01-02']), 'time_ok': [True]})\n\n"
        "def trade_function(df: pd.DataFrame) -> pd.DataFrame:\n"
        "    return df.assign(score=1.0)\n\n"
        "Strategy = create_strategy_class(\n"
        "    trade_function=trade_function,\n"
        "    strategy_meta=STRATEGY_META,\n"
        "    build_time_ok=build_time_ok,\n"
        ")\n",
        encoding="utf-8",
    )

    strategy = load_strategy(str(strategy_path))
    result = strategy.trade_function(
        pd.DataFrame(
            {
                "trade_date": ["20240102"],
                "stock_code": ["000001.SZ"],
            }
        )
    )

    assert strategy.STRATEGY_META["portfolio_num_j"] == 1
    assert "score" in result.columns
    timing_df = strategy.build_time_ok("000001.SZ")
    assert bool(timing_df["time_ok"].iloc[0]) is True
