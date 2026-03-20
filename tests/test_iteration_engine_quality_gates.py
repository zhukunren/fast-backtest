from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.iteration_engine import IterationEngine


def _make_cfg(*, diagnostics_enabled: bool, multi_start_enabled: bool):
    return SimpleNamespace(
        ai=SimpleNamespace(
            min_trades=3,
            min_num_days=5,
        ),
        diagnostics=SimpleNamespace(
            enabled=diagnostics_enabled,
            max_top1_profit_share=0.80,
            max_trade_return_hhi=0.20,
            multi_start_enabled=multi_start_enabled,
            min_multi_start_robust_score=0.10,
        ),
    )


def test_check_quality_gates_applies_diagnostic_thresholds():
    engine = object.__new__(IterationEngine)
    cfg = _make_cfg(diagnostics_enabled=True, multi_start_enabled=True)
    metrics = {"num_days": 20.0}
    summary_df = pd.DataFrame({"交易笔数": [6]})
    diagnostics = {
        "concentration": {
            "top1_slot_profit_share": 0.91,
            "trade_return_hhi": 0.28,
        },
        "multi_start": {
            "robust_score": 0.05,
        },
    }

    ok, failures = engine._check_quality_gates(metrics, summary_df, diagnostics, cfg)

    assert not ok
    assert "top1_slot_profit_share=0.9100 > 0.8000" in failures
    assert "trade_return_hhi=0.2800 > 0.2000" in failures
    assert "multi_start_robust_score=0.0500 < 0.1000" in failures


def test_check_quality_gates_skips_diagnostics_when_disabled():
    engine = object.__new__(IterationEngine)
    cfg = _make_cfg(diagnostics_enabled=False, multi_start_enabled=False)
    metrics = {"num_days": 20.0}
    summary_df = pd.DataFrame({"交易笔数": [6]})

    ok, failures = engine._check_quality_gates(metrics, summary_df, None, cfg)

    assert ok
    assert failures == []
