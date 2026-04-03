from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.allocation.allocator import build_trade_segments
from backtest.results import AllocationBuildResult
from config import get_config
from core.exceptions import DataValidationError
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_spec
from strategies.base import BaseStrategy


class GroupCapStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 3,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }

    def trade_function(self, df):
        return df


@contextmanager
def _with_env(*, enable_group_diversify: bool, group_by: str, max_per_group_per_day: int, fallback: str):
    keys = [
        "FAST_PIPELINE",
        "RUN_QUIET",
        "CLEAR_OUTPUTS",
        "PORTFOLIO_ENGINE",
        "PORTFOLIO_EMPTY_REENTRY_MODE",
        "PORTFOLIO_SLOT_ASSIGNMENT_MODE",
        "PORTFOLIO_ENABLE_GROUP_DIVERSIFY",
        "PORTFOLIO_DIVERSIFY_GROUP_BY",
        "PORTFOLIO_MAX_PER_GROUP_PER_DAY",
        "PORTFOLIO_GROUP_CAP_FALLBACK",
        "EXEC_BUY_TIMING",
        "EXEC_SELL_TIMING",
        "EXEC_SHIFT_T1",
        "EXEC_ALLOW_INTRADAY",
        "TC_NO_TRADE_DAY",
        "TC_LIMIT_ENABLE",
        "TC_REQUIRE_NEXT_BAR",
    ]
    old = {key: os.environ.get(key) for key in keys}
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["RUN_QUIET"] = "1"
    os.environ["CLEAR_OUTPUTS"] = "0"
    os.environ["PORTFOLIO_ENGINE"] = "legacy"
    os.environ["PORTFOLIO_EMPTY_REENTRY_MODE"] = "fill_all"
    os.environ["PORTFOLIO_SLOT_ASSIGNMENT_MODE"] = "fixed"
    os.environ["PORTFOLIO_ENABLE_GROUP_DIVERSIFY"] = "1" if enable_group_diversify else "0"
    os.environ["PORTFOLIO_DIVERSIFY_GROUP_BY"] = group_by
    os.environ["PORTFOLIO_MAX_PER_GROUP_PER_DAY"] = str(max_per_group_per_day)
    os.environ["PORTFOLIO_GROUP_CAP_FALLBACK"] = fallback
    os.environ["EXEC_BUY_TIMING"] = "next_open"
    os.environ["EXEC_SELL_TIMING"] = "signal_close"
    os.environ["EXEC_SHIFT_T1"] = "0"
    os.environ["EXEC_ALLOW_INTRADAY"] = "0"
    os.environ["TC_NO_TRADE_DAY"] = "0"
    os.environ["TC_LIMIT_ENABLE"] = "0"
    os.environ["TC_REQUIRE_NEXT_BAR"] = "1"
    get_config(reload=True)
    try:
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_config(reload=True)


def _price_df_for(code: str, trade_days: list[pd.Timestamp]) -> pd.DataFrame:
    directions = ["buy", "sell", "", ""]
    return pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": [code] * len(trade_days),
            "open": [10.0, 10.1, 10.2, 10.3],
            "high": [10.5, 10.6, 10.7, 10.8],
            "low": [9.5, 9.6, 9.7, 9.8],
            "close": [10.2, 10.3, 10.4, 10.5],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "direction": directions,
        }
    )


def _build_signal_df(rows: list[dict]) -> tuple[pd.DataFrame, list[pd.Timestamp], dict[str, pd.DataFrame]]:
    trade_days = pd.date_range("2024-01-02", periods=4, freq="D").tolist()
    signal_rows = []
    price_data: dict[str, pd.DataFrame] = {}
    for row in rows:
        signal_rows.append(
            {
                "trade_date": trade_days[0],
                "stock_code": row["stock_code"],
                "direction": "buy",
                "score": row["score"],
                **{k: v for k, v in row.items() if k not in {"stock_code", "score"}},
            }
        )
        price_data[row["stock_code"]] = _price_df_for(row["stock_code"], trade_days)
    return pd.DataFrame(signal_rows), trade_days, price_data


def _run_allocator(
    *,
    enable_group_diversify: bool = True,
    group_by: str,
    max_per_group_per_day: int,
    fallback: str,
    rows: list[dict],
) -> AllocationBuildResult:
    with _with_env(
        enable_group_diversify=enable_group_diversify,
        group_by=group_by,
        max_per_group_per_day=max_per_group_per_day,
        fallback=fallback,
    ):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = GroupCapStrategy()
        signal_df, trade_days, price_data = _build_signal_df(rows)
        for code, price_df in price_data.items():
            price_frames[code] = price_df
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        return build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )


def _entry_codes_by_slot(out: AllocationBuildResult) -> dict[str, list[str]]:
    return {
        key: df.loc[df["direction"].eq("buy"), "stock_code"].astype(str).tolist()
        for key, df in sorted(out.trading_dfs.items())
    }


def test_group_cap_strict_leaves_slot_empty_when_unique_groups_exhausted():
    out = _run_allocator(
        group_by="cluster_id",
        max_per_group_per_day=1,
        fallback="strict",
        rows=[
            {"stock_code": "300001.SZ", "score": 3.0, "cluster_id": "alpha"},
            {"stock_code": "300002.SZ", "score": 2.0, "cluster_id": "alpha"},
            {"stock_code": "688001.SH", "score": 1.0, "cluster_id": "beta"},
        ],
    )

    assert _entry_codes_by_slot(out) == {
        "df_1_1": ["300001.SZ"],
        "df_1_2": ["688001.SH"],
        "df_1_3": [],
    }


def test_group_cap_relax_backfills_deferred_same_group_candidate():
    out = _run_allocator(
        group_by="cluster_id",
        max_per_group_per_day=1,
        fallback="relax",
        rows=[
            {"stock_code": "300001.SZ", "score": 3.0, "cluster_id": "alpha"},
            {"stock_code": "300002.SZ", "score": 2.0, "cluster_id": "alpha"},
            {"stock_code": "688001.SH", "score": 1.0, "cluster_id": "beta"},
        ],
    )

    assert _entry_codes_by_slot(out) == {
        "df_1_1": ["300001.SZ"],
        "df_1_2": ["688001.SH"],
        "df_1_3": ["300002.SZ"],
    }


def test_group_cap_supports_custom_signal_column():
    out = _run_allocator(
        group_by="cluster_id",
        max_per_group_per_day=1,
        fallback="strict",
        rows=[
            {"stock_code": "300001.SZ", "score": 3.0, "cluster_id": "alpha"},
            {"stock_code": "688001.SH", "score": 2.0, "cluster_id": "alpha"},
            {"stock_code": "301001.SZ", "score": 1.0, "cluster_id": "beta"},
        ],
    )

    assert _entry_codes_by_slot(out) == {
        "df_1_1": ["300001.SZ"],
        "df_1_2": ["301001.SZ"],
        "df_1_3": [],
    }


def test_group_cap_master_switch_disables_diversification_even_if_suboptions_are_set():
    out = _run_allocator(
        enable_group_diversify=False,
        group_by="cluster_id",
        max_per_group_per_day=1,
        fallback="strict",
        rows=[
            {"stock_code": "300001.SZ", "score": 3.0, "cluster_id": "alpha"},
            {"stock_code": "300002.SZ", "score": 2.0, "cluster_id": "alpha"},
            {"stock_code": "688001.SH", "score": 1.0, "cluster_id": "beta"},
        ],
    )

    assert _entry_codes_by_slot(out) == {
        "df_1_1": ["300001.SZ"],
        "df_1_2": ["300002.SZ"],
        "df_1_3": ["688001.SH"],
    }


@pytest.mark.parametrize("group_by", ["code_prefix", "market"])
def test_group_cap_rejects_removed_builtin_group_modes(group_by: str):
    with pytest.raises(DataValidationError, match="no longer supports|不再支持内置分组"):
        _run_allocator(
            group_by=group_by,
            max_per_group_per_day=1,
            fallback="strict",
            rows=[
                {"stock_code": "300001.SZ", "score": 3.0},
                {"stock_code": "300002.SZ", "score": 2.0},
                {"stock_code": "688001.SH", "score": 1.0},
            ],
        )
