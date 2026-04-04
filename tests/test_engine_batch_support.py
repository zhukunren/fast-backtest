from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_batch_support import _build_stock_industry_map_from_df, build_backtest_universe_df


pytestmark = pytest.mark.unit


def _make_cfg(*, exclude_bj: bool = False, exclude_st: bool = False, prefixes: tuple[str, ...] = ()):
    return SimpleNamespace(
        backtest=SimpleNamespace(
            exclude_bj=exclude_bj,
            exclude_st=exclude_st,
            universe_prefixes=prefixes,
        )
    )


def test_build_stock_industry_map_normalizes_codes_filters_blanks_and_keeps_first_match() -> None:
    universe_df = pd.DataFrame(
        {
            "stock_code": [" aaa.sz ", "", "AAA.SZ", "BBB.SZ", "ccc.sz"],
            "industry": ["计算机", "空白", "后续重复", "电子", "医药"],
        }
    )

    result = _build_stock_industry_map_from_df(
        universe_df,
        stock_code_list=["AAA.SZ", " ccc.sz ", None, ""],
    )

    assert result == {
        "AAA.SZ": "计算机",
        "CCC.SZ": "医药",
    }


def test_build_backtest_universe_df_registers_st_codes_and_applies_filters() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "430001.BJ", "300001.SZ", "688001.SH"],
            "stock_name": ["*ST Alpha", "普通北交", "  st Beta", "成长股"],
        }
    )

    with patch("backtest.engine_batch_support.get_all_stocks", return_value=all_stocks), patch(
        "backtest.engine_batch_support.register_st_codes"
    ) as register_mock:
        result = build_backtest_universe_df(
            cfg=_make_cfg(exclude_bj=True, exclude_st=True, prefixes=("300", "688"))
        )

    register_mock.assert_called_once_with({"000001.SZ", "300001.SZ"})
    assert result["stock_code"].tolist() == ["688001.SH"]
    assert result["stock_name"].tolist() == ["成长股"]
