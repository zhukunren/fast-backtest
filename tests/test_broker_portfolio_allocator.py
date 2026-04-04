from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.broker.portfolio_allocator import allocate_weights


pytestmark = pytest.mark.unit


def test_score_weighted_clips_negative_scores_for_long_only():
    df = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ", "CCC.SZ"],
            "score": [2.0, -1.0, 0.0],
        }
    )

    out = allocate_weights(df, method="score_weighted", score_col="score", max_positions=3)
    weight_map = {code: weight for code, weight in out}

    assert abs(sum(weight_map.values()) - 1.0) < 1e-12
    assert weight_map["AAA.SZ"] == 1.0
    assert weight_map["BBB.SZ"] == 0.0
    assert weight_map["CCC.SZ"] == 0.0


def test_score_weighted_falls_back_to_equal_when_all_scores_non_positive():
    df = pd.DataFrame(
        {
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "score": [0.0, -1.0],
        }
    )

    out = allocate_weights(df, method="score_weighted", score_col="score", max_positions=2)
    weight_map = {code: weight for code, weight in out}

    assert abs(weight_map["AAA.SZ"] - 0.5) < 1e-12
    assert abs(weight_map["BBB.SZ"] - 0.5) < 1e-12
