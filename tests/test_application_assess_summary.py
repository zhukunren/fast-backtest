from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.console import WarningCollector
from app.run_summary_service import RunSummaryService, build_assess_summary_metrics, build_universe_summary_line
from core.exceptions import ConfigurationError
from strategies.api import LoadedStrategyDescriptor
from tests_support.run_result_factory import assess_result

pytestmark = pytest.mark.unit


def test_build_universe_summary_line_reflects_configured_scope_and_filters() -> None:
    cfg = SimpleNamespace(
        backtest=SimpleNamespace(universe_prefixes=("300", "301", "688"), exclude_bj=True, exclude_st=True)
    )

    assert build_universe_summary_line(cfg) == "回测范围: 创业板、科创板（排除北交所、排除ST）"


def test_print_final_summary_for_assess_mode_outputs_aggregate_metrics():
    outputs: list[str] = []
    service = RunSummaryService()
    ctx = SimpleNamespace(
        cfg=SimpleNamespace(
            run=SimpleNamespace(run_mode="assess"), backtest=SimpleNamespace(start_time="20240101", end_time="20251231")
        ),
        start_ts=time.time() - 1,
        run_id="test_run",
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

    service.print_final_summary(ctx, assess_result(summary_df=summary_df))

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
    service = RunSummaryService()
    ctx = SimpleNamespace(
        cfg=SimpleNamespace(
            run=SimpleNamespace(run_mode="assess"), backtest=SimpleNamespace(start_time="20240101", end_time="20251231")
        ),
        start_ts=time.time() - 1,
        run_id="test_run",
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

    service.print_final_summary(ctx, assess_result(summary_df=summary_df))

    text = "\n".join(outputs)
    assert "评估股票数: 128" in text
    assert "总交易笔数: 10" in text


def test_build_assess_summary_metrics_returns_weighted_aggregates() -> None:
    summary_df = pd.DataFrame(
        [
            {
                "评估股票数": 2,
                "交易笔数": 4,
                "收益率为正的交易笔数": 3,
                "单笔平均收益率*交易笔数": 0.20,
                "未加权交易笔数": 4,
                "未加权平均每笔收益率": 0.05,
                "按股票等权平均单笔收益率": 0.04,
                "TopN后交易段交易笔数": 5,
                "TopN后交易段平均每笔收益率": 0.03,
                "TopN后交易段胜率": 0.6,
            },
            {
                "评估股票数": 1,
                "交易笔数": 6,
                "收益率为正的交易笔数": 2,
                "单笔平均收益率*交易笔数": 0.30,
                "未加权交易笔数": 6,
                "未加权平均每笔收益率": 0.05,
                "按股票等权平均单笔收益率": 0.06,
                "TopN后交易段交易笔数": 0,
                "TopN后交易段平均每笔收益率": 0.0,
                "TopN后交易段胜率": 0.0,
            },
        ]
    )

    metrics = build_assess_summary_metrics(summary_df)

    assert metrics is not None
    assert metrics.stock_count == 3
    assert metrics.trade_count == 10
    assert metrics.avg_rate == 0.05
    assert metrics.win_rate == 0.5
    assert metrics.unweighted_avg == 0.05
    assert round(float(metrics.stock_equal_avg or 0.0), 6) == round((0.04 * 2 + 0.06 * 1) / 3, 6)
    assert metrics.topn_trade_count == 5
    assert metrics.topn_avg == 0.03
    assert metrics.topn_win_rate == 0.6


def test_multiline_assess_pools_topn_trades_and_traded_stocks_with_older_summaries() -> None:
    summary = pd.DataFrame(
        [
            {
                "评估股票数": 1,
                "交易股票数": 2,
                "按股票等权平均单笔收益率": 0.05,
                "TopN后交易段交易笔数": 1,
                "TopN后交易段收益率为正的交易笔数": 1,
                "TopN后交易段平均每笔收益率": 0.05,
            },
            {
                "评估股票数": 1,
                "按股票等权平均单笔收益率": 0.02,
                "TopN后交易段交易笔数": 2,
                "TopN后交易段胜率": 0.5,
                "TopN后交易段平均每笔收益率": 0.02,
            },
        ]
    )

    metrics = build_assess_summary_metrics(summary)
    assert metrics is not None
    assert metrics.topn_trade_count == 3
    assert metrics.topn_win_rate == pytest.approx(2 / 3)
    assert metrics.topn_avg == pytest.approx(0.03)
    assert metrics.stock_equal_avg == pytest.approx(0.04)


def test_strategy_descriptor_rejects_invalid_risk_config() -> None:
    strategy = SimpleNamespace(
        STRATEGY_META={
            "sort_spec": ["-score"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {"enable_nv": "invalid_bool"},
        }
    )

    with pytest.raises(ConfigurationError, match=r"risk\.enable_nv.*bool"):
        LoadedStrategyDescriptor.build(module_path="tests.invalid_risk_strategy", strategy=strategy)


def test_print_final_summary_rejects_non_run_result() -> None:
    service = RunSummaryService()
    ctx = SimpleNamespace(
        cfg=SimpleNamespace(
            run=SimpleNamespace(run_mode="curve"), backtest=SimpleNamespace(start_time="20240101", end_time="20240131")
        ),
        start_ts=time.time(),
        run_id="bad_input",
        output_root=Path("."),
        run_meta_dir=Path("."),
        logger=logging.getLogger("test_summary_requires_run_result"),
        raw_print=lambda *args: None,
        warn_collector=WarningCollector(),
        meta={"extra": {"status": "running"}},
    )

    try:
        service.print_final_summary(ctx, None)
    except TypeError as exc:
        assert "RunResult" in str(exc)
    else:
        raise AssertionError("non-run-result input should fail fast")
