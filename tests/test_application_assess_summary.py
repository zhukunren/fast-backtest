from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.application import BacktestApplication
from app.console import WarningCollector


def test_print_final_summary_for_assess_mode_outputs_aggregate_metrics():
    outputs: list[str] = []
    app = BacktestApplication()
    ctx = SimpleNamespace(
        cfg=SimpleNamespace(
            run=SimpleNamespace(run_mode="assess"),
            backtest=SimpleNamespace(start_time="20240101", end_time="20251231"),
        ),
        start_ts=time.time() - 1,
        run_id="test_run",
        store=SimpleNamespace(),
        output_root=Path("."),
        run_meta_dir=Path("."),
        logger=logging.getLogger("test_assess_summary"),
        raw_print=lambda *args: outputs.append(" ".join(str(a) for a in args)),
        warn_collector=WarningCollector(),
        meta={"extra": {"status": "running"}},
    )
    summary_df = pd.DataFrame(
        [
            {
                "评估股票数": 1,
                "交易笔数": 4,
                "收益率为正的交易笔数": 3,
                "收益率为负的交易笔数": 1,
                "收益率为0的交易笔数": 0,
                "单笔平均收益率*交易笔数": 0.20,
                "未加权交易笔数": 4,
                "未加权平均每笔收益率": 0.05,
                "按股票等权平均单笔收益率": 0.05,
                "TopN后交易段交易笔数": 10,
                "TopN后交易段平均每笔收益率": 0.04,
                "TopN后交易段胜率": 0.6,
            },
            {
                "评估股票数": 1,
                "交易笔数": 6,
                "收益率为正的交易笔数": 2,
                "收益率为负的交易笔数": 3,
                "收益率为0的交易笔数": 1,
                "单笔平均收益率*交易笔数": 0.30,
                "未加权交易笔数": 6,
                "未加权平均每笔收益率": 0.05,
                "按股票等权平均单笔收益率": 0.03,
                "TopN后交易段交易笔数": 0,
                "TopN后交易段平均每笔收益率": 0.0,
                "TopN后交易段胜率": 0.0,
            },
        ]
    )

    with patch.object(BacktestApplication, "_write_running_metadata", return_value=ctx.meta):
        app._print_final_summary(ctx, summary_df)

    text = "\n".join(outputs)
    assert "评估股票数: 2" in text
    assert "总交易笔数: 10" in text
    assert "平均单笔收益率: 5.00%" in text
    assert "未加权平均单笔收益率: 5.00%" in text
    assert "按股票等权平均单笔收益率: 4.00%" in text
    assert "胜率: 50.00%" in text
    assert "TopN后交易段交易笔数: 10" in text
    assert "TopN后交易段平均每笔收益率: 4.00%" in text
    assert "TopN后交易段胜率: 60.00%" in text


def test_print_final_summary_for_assess_mode_prefers_explicit_stock_count_column():
    outputs: list[str] = []
    app = BacktestApplication()
    ctx = SimpleNamespace(
        cfg=SimpleNamespace(
            run=SimpleNamespace(run_mode="assess"),
            backtest=SimpleNamespace(start_time="20240101", end_time="20251231"),
        ),
        start_ts=time.time() - 1,
        run_id="test_run",
        store=SimpleNamespace(),
        output_root=Path("."),
        run_meta_dir=Path("."),
        logger=logging.getLogger("test_assess_summary_explicit_stock_count"),
        raw_print=lambda *args: outputs.append(" ".join(str(a) for a in args)),
        warn_collector=WarningCollector(),
        meta={"extra": {"status": "running"}},
    )
    summary_df = pd.DataFrame(
        [
            {
                "评估股票数": 128,
                "交易笔数": 10,
                "收益率为正的交易笔数": 6,
                "收益率为负的交易笔数": 4,
                "单笔平均收益率*交易笔数": 0.5,
            }
        ]
    )

    with patch.object(BacktestApplication, "_write_running_metadata", return_value=ctx.meta):
        app._print_final_summary(ctx, summary_df)

    text = "\n".join(outputs)
    assert "评估股票数: 128" in text
    assert "总交易笔数: 10" in text


def test_log_strategy_contract_raises_on_invalid_risk_config():
    app = BacktestApplication()
    ctx = SimpleNamespace(
        run_id="test_run",
        cfg=SimpleNamespace(strategy=SimpleNamespace(module="strategies.builtin.offline_smoke"), run=SimpleNamespace(quiet=True)),
        logger=logging.getLogger("test_invalid_risk_cfg"),
    )
    strategy = SimpleNamespace(
        STRATEGY_META={
            "sort_spec": ["-score"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {
                "enable_nv": "invalid_bool",
            },
        },
        trade_function=lambda df: df,
    )

    try:
        app._log_strategy_contract(ctx, strategy)
    except Exception as exc:
        msg = str(exc)
        assert ("risk.enable_nv" in msg) or ("bool" in msg.lower())
    else:
        raise AssertionError("invalid risk config should fail fast")
