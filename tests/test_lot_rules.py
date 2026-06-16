from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from trading.lot_rules import normalize_buy_qty, normalize_sell_qty


def test_main_board_buy_qty_uses_configured_lot_size() -> None:
    assert normalize_buy_qty("000001.SZ", 250, lot_size=100) == 200
    assert normalize_buy_qty("000001.SZ", 99, lot_size=100) == 0


def test_star_market_buy_qty_min_200_then_one_share_step() -> None:
    assert normalize_buy_qty("688001.SH", 199, lot_size=100) == 0
    assert normalize_buy_qty("688001.SH", 200, lot_size=100) == 200
    assert normalize_buy_qty("688001.SH", 250, lot_size=100) == 250


def test_sell_qty_allows_full_odd_lot_close() -> None:
    assert normalize_sell_qty("000001.SZ", 50, position_qty=50, lot_size=100) == 50
    assert normalize_sell_qty("000001.SZ", 50, position_qty=150, lot_size=100) == 0
    assert normalize_sell_qty("688001.SH", 125, position_qty=125, lot_size=100) == 125
