from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.engine_batch_support import resolve_backtest_universe
from core.universe import build_config_universe_spec, universe_code_hash


pytestmark = pytest.mark.unit


def _cfg(*, prefixes=("300", "688"), exclude_bj=True, exclude_st=True):
    return SimpleNamespace(
        backtest=SimpleNamespace(
            universe_prefixes=prefixes,
            exclude_bj=exclude_bj,
            exclude_st=exclude_st,
            benchmark_code="399006.SZ",
            benchmark_name="创业板指",
        )
    )


def test_build_config_universe_spec_carries_strategy_assumption() -> None:
    strategy_spec = SimpleNamespace(
        universe_assumption={
            "type": "config_filters",
            "prefixes": ["300", "688"],
            "filters": {"exclude_st": True},
            "universe_locked": True,
        }
    )

    spec = build_config_universe_spec(cfg=_cfg(), strategy_spec=strategy_spec)
    payload = spec.to_dict()

    assert spec.kind == "config_filters"
    assert spec.source == "config.backtest"
    assert spec.prefixes == ("300", "688")
    assert spec.exclude_bj is True
    assert spec.exclude_st is True
    assert spec.locked is True
    assert payload["assumption"]["filters"]["exclude_st"] is True


def test_resolve_backtest_universe_from_config_filters_stock_basic() -> None:
    all_stocks = pd.DataFrame(
        {
            "stock_code": ["000001.SZ", "300001.SZ", "688001.SH", "430001.BJ"],
            "stock_name": ["普通股", "成长股", "科创股", "北交股"],
        }
    )

    with patch("backtest.engine_batch_support.get_all_stocks", return_value=all_stocks), patch(
        "backtest.engine_batch_support.register_st_codes"
    ):
        resolution = resolve_backtest_universe(cfg=_cfg(prefixes=("300", "688"), exclude_bj=True))

    assert resolution.source == "config.backtest"
    assert resolution.stock_code_list == ("300001.SZ", "688001.SH")
    assert resolution.stock_count == 2
    assert len(resolution.stock_code_hash) == 64
    assert resolution.to_dict()["prefixes"] == ["300", "688"]
    assert resolution.metadata["stock_basic_rows_after_filters"] == 2


def test_resolve_backtest_universe_from_runtime_stock_code_list() -> None:
    resolution = resolve_backtest_universe(
        cfg=_cfg(),
        stock_code_list=[" aaa.sz ", "", None, "bbb.sz", "AAA.SZ"],
    )

    assert resolution.source == "runtime.stock_code_list"
    assert resolution.spec.kind == "runtime_symbols"
    assert resolution.stock_code_list == ("AAA.SZ", "BBB.SZ", "AAA.SZ")
    assert resolution.metadata == {"input_count": 5, "resolved_count": 3}
    assert resolution.to_dict()["stock_code_hash"] == universe_code_hash(("AAA.SZ", "BBB.SZ", "AAA.SZ"))
