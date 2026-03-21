from __future__ import annotations

import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import search_ge2_highwin_reversal_candidates as search


search.OUTPUT_ROOT = ROOT / "research" / "_runs" / "ge2_highwin_reversal_current_20230101_20251231"
IO_ROOT = search.OUTPUT_ROOT / "_io"
os.environ["SIGNAL_DATA_DIR"] = str(IO_ROOT / "signal_data")
os.environ["STOCK_DATA_DIR"] = str(IO_ROOT / "stock_data")
os.environ["TRADE_DATA_DIR"] = str(IO_ROOT / "trade_data")
os.environ["RETURN_DATE_DIR"] = str(IO_ROOT / "return_date")
os.environ["RETURN_DATE_WITH_RETURNS_DIR"] = str(IO_ROOT / "return_date_with_returns")
os.environ["NET_VALUE_UNIQUE_DATE_DIR"] = str(IO_ROOT / "net_value_unique_date")


if __name__ == "__main__":
    raise SystemExit(search.main())

