from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from tools.strategy_migration_local_capture import _unsupported_spec
from tools.strategy_migration_mode_capture import (
    _single_snapshot,
    _stable_single_result,
)
from tools.strategy_migration_mode_capture_fixed import (
    _quote_identity,
    capture_fixed_rebalance,
)


pytestmark = pytest.mark.unit


def _price_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2025-01-02", "2025-01-03"]),
            "stock_code": ["688766.SH", "688766.SH"],
            "open": [10.0, 10.2],
            "high": [10.3, 10.4],
            "low": [9.8, 10.0],
            "close": [10.2, 10.3],
            "volume": [1000.0, 1100.0],
        }
    )


def test_single_snapshot_marks_topn_as_not_applicable() -> None:
    frame = _price_frame()
    built = frame.assign(
        rsi=[30.0, 35.0],
        ma60=[10.0, 10.1],
        buy_signal_raw=[True, False],
        sell_signal_raw=[False, True],
        buy_signal=[True, False],
        sell_signal=[False, True],
        direction=["buy", "sell"],
        position=[1, 0],
        score=[0.0, 0.0],
    )

    snapshot = _single_snapshot(frame, built)

    assert len(snapshot["stages"]["features"]) == 2
    assert len(snapshot["stages"]["market"]) == 2
    assert len(snapshot["stages"]["raw_signal"]) == 2
    assert snapshot["stages"]["topn"] == [
        {
            "row_position": 0,
            "stock_code": "688766.SH",
            "stage_status": "not_applicable",
            "selection_contract": "single_stock_no_topn",
        }
    ]


def test_single_financial_projection_excludes_runtime_timings() -> None:
    first = _stable_single_result(
        {
            "_t_read_sec": 0.01,
            "summary": {"return": 0.2, "_t_state_machine_sec": 0.03},
            "trades_df": pd.DataFrame({"return": [0.1]}),
        }
    )
    second = _stable_single_result(
        {
            "_t_read_sec": 0.99,
            "summary": {"return": 0.2, "_t_state_machine_sec": 0.88},
            "trades_df": pd.DataFrame({"return": [0.1]}),
        }
    )

    assert first.keys() == second.keys()
    pd.testing.assert_frame_equal(first["trades_df"], second["trades_df"])
    assert first["summary"] == second["summary"]
    assert "_t_read_sec" not in first
    assert "_t_state_machine_sec" not in first["summary"]


def test_board_member_owner_requires_explicit_snapshot() -> None:
    from strategies.api import load_strategy_descriptor

    descriptor = load_strategy_descriptor(
        "strategy_library.custom.limitup_gene_pullback_board_top2",
        reload_module=True,
    )

    assert "require_board_member" in _unsupported_spec(descriptor)
    assert "require_board_member" not in _unsupported_spec(
        descriptor,
        board_member_path=Path("data/ths_index_member_dict.json"),
    )


def test_fixed_quote_identity_requires_every_target_file(tmp_path: Path) -> None:
    quote_dir = tmp_path / "quotes"
    (quote_dir / "prices").mkdir(parents=True)
    (quote_dir / "prices" / "510300.SH.csv").write_text(
        "trade_date,open,high,low,close,volume\n20250102,10,10,10,10,100\n",
        encoding="utf-8",
    )

    identity = _quote_identity(quote_dir, ["510300.SH"])

    assert identity["files"][0]["code"] == "510300.SH"
    assert len(identity["files"][0]["sha256"]) == 64
    with pytest.raises(ValueError, match="fixed_rebalance quote missing"):
        _quote_identity(quote_dir, ["510300.SH", "510500.SH"])


def test_fixed_capture_fails_closed_without_real_quotes(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="explicit real ETF quote directory"):
        capture_fixed_rebalance(
            tmp_path / "capture",
            module="strategy_library.custom.global_etf_monthly_rebalance",
            quote_dir=None,
        )
