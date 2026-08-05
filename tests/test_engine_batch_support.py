from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.engine_batch_support import (
    _backtest_stock_code_list,
    _build_stock_industry_map_from_df,
    _load_stock_industry_map,
    _normalize_stock_industry_frame,
    _normalized_nonempty_stock_codes,
    _should_attach_industry_to_signals,
    build_backtest_universe_df,
    resolve_backtest_universe,
)


pytestmark = pytest.mark.unit


def _make_cfg(
    *,
    exclude_bj: bool = False,
    exclude_st: bool = False,
    prefixes: tuple[str, ...] = (),
) -> SimpleNamespace:
    return SimpleNamespace(
        backtest=SimpleNamespace(
            exclude_bj=exclude_bj,
            exclude_st=exclude_st,
            universe_prefixes=prefixes,
            benchmark_code="399006.SZ",
            benchmark_name="创业板指",
        ),
        portfolio=SimpleNamespace(
            enable_group_diversify=False,
            diversify_group_by="none",
        ),
    )


def test_build_stock_industry_map_normalizes_codes_and_keeps_first_match() -> None:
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

    assert result == {"AAA.SZ": "计算机", "CCC.SZ": "医药"}


def test_normalize_stock_industry_frame_keeps_required_columns() -> None:
    normalized = _normalize_stock_industry_frame(
        pd.DataFrame(
            {
                "stock_code": [" aaa.sz ", "", None],
                "industry": ["计算机", "空白", "电子"],
                "other": [1, 2, 3],
            }
        )
    )

    assert normalized is not None
    assert normalized.columns.tolist() == ["stock_code", "industry"]
    assert normalized["stock_code"].tolist() == ["AAA.SZ"]


def test_load_stock_industry_map_skips_source_for_empty_universe() -> None:
    with patch("backtest.engine_batch_support.get_all_stocks") as get_all_stocks_mock:
        result = _load_stock_industry_map(
            cfg=SimpleNamespace(),
            stock_code_list=[],
            universe_df=None,
        )

    assert result == {}
    get_all_stocks_mock.assert_not_called()


def test_normalized_nonempty_stock_codes_preserves_order() -> None:
    assert _normalized_nonempty_stock_codes(
        [" aaa.sz ", "", None, "BBB.SZ", "aaa.sz"]
    ) == ["AAA.SZ", "BBB.SZ", "AAA.SZ"]


@pytest.mark.parametrize(
    ("enabled", "group_by", "expected"),
    [
        (False, "industry", False),
        (True, "none", False),
        (True, "industry", True),
        (True, " INDUSTRY ", True),
    ],
)
def test_should_attach_industry_only_for_industry_diversification(
    enabled: bool,
    group_by: str,
    expected: bool,
) -> None:
    cfg = _make_cfg()
    cfg.portfolio.enable_group_diversify = enabled
    cfg.portfolio.diversify_group_by = group_by

    assert _should_attach_industry_to_signals(cfg) is expected


def test_build_backtest_universe_df_registers_st_codes_and_applies_filters() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "430001.BJ", "300001.SZ", "688001.SH"],
            "stock_name": ["*ST Alpha", "普通北交", "  st Beta", "成长股"],
        }
    )

    with patch(
        "backtest.engine_batch_support.get_all_stocks",
        return_value=all_stocks,
    ), patch("backtest.engine_batch_support.register_st_codes") as register_mock:
        result = build_backtest_universe_df(
            cfg=_make_cfg(exclude_bj=True, exclude_st=True, prefixes=("300", "688"))
        )

    register_mock.assert_called_once_with({"000001.SZ", "300001.SZ"})
    assert result["stock_code"].tolist() == ["688001.SH"]


def test_build_backtest_universe_df_warns_without_stock_name() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "300001.SZ"],
            "industry": ["银行", "计算机"],
        }
    )

    with patch(
        "backtest.engine_batch_support.get_all_stocks",
        return_value=all_stocks,
    ), patch("backtest.engine_batch_support.register_st_codes") as register_mock, patch(
        "backtest.engine_batch_support.log_warn"
    ) as warn_mock:
        result = build_backtest_universe_df(cfg=_make_cfg(exclude_st=True))

    register_mock.assert_not_called()
    warn_mock.assert_called_once()
    assert result["stock_code"].tolist() == ["000001.SZ", "300001.SZ"]


def test_backtest_stock_code_list_coerces_values_in_order() -> None:
    universe_df = pd.DataFrame({"stock_code": ["000001.SZ", 300001, None]})

    assert _backtest_stock_code_list(universe_df) == ["000001.SZ", "300001", "None"]


def test_resolve_backtest_universe_uses_explicit_runtime_symbols() -> None:
    resolution = resolve_backtest_universe(
        cfg=_make_cfg(),
        stock_code_list=[" aaa.sz ", "", None, "BBB.SZ"],
        strategy_spec=None,
    )

    assert resolution.stock_code_list == ("AAA.SZ", "BBB.SZ")
    assert resolution.source == "runtime.stock_code_list"
    assert resolution.metadata == {"input_count": 4, "resolved_count": 2}
