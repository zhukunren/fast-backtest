from __future__ import annotations

from unittest.mock import patch

from core.exceptions import DataValidationError
from tools.multi_strategy_backtest import BatchSessionPlan, _load_price_cache


def test_load_price_cache_falls_back_when_preload_fails(capsys) -> None:
    plan = BatchSessionPlan(
        stock_code_list=("AAA.SZ",),
        start_time_read="20240101",
        end_time_read="20240131",
        preload_prices=True,
    )

    with patch(
        "tools.multi_strategy_backtest.build_shared_price_frame_cache_from_mysql",
        side_effect=DataValidationError("MySQL 查询列不存在: wanted_cols=['pre_close']"),
    ):
        cache = _load_price_cache(plan, cfg=object())

    assert cache is None
    assert "批量预加载行情失败，已回退逐股读取" in capsys.readouterr().err
