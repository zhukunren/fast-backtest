from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
from sqlalchemy.exc import OperationalError

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data import market_data


def _make_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "open": [10.0, 10.5],
            "high": [10.8, 11.0],
            "low": [9.9, 10.2],
            "close": [10.6, 10.9],
        }
    )


def _fake_read_sql(query, con=None, params=None):
    query_str = str(query)
    if "volume" in query_str:
        raise OperationalError(query_str, params, Exception("Unknown column 'volume' in 'field list'"))
    if "`vol`" in query_str:
        raise OperationalError(query_str, params, Exception("Unknown column 'vol' in 'field list'"))
    return _make_df()


def main() -> None:
    cfg = SimpleNamespace(mysql=SimpleNamespace(ths_index_db="ths_index_daily"))
    with patch("data.market_data.get_config", return_value=cfg), patch(
        "data.market_data._get_mysql_engine", return_value=object()
    ), patch("data.market_data.pd.read_sql", side_effect=_fake_read_sql):
        df = market_data.read_thsindex_daily_from_mysql(
            "883300.TI",
            start_date="20240101",
            end_date="20240131",
            columns=["trade_date", "close", "volume", "open", "high", "low"],
        )

    for col in ("trade_date", "open", "high", "low", "close"):
        if col not in df.columns:
            raise AssertionError(f"missing column: {col}")
    if "volume" in df.columns:
        raise AssertionError("volume should be dropped when missing")

    print("[OK] read_thsindex fallback")


if __name__ == "__main__":
    main()
