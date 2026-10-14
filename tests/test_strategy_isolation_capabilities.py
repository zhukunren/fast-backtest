"""Real worker formulas with trusted PIT, market, industry and timing stages."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from strategies.isolation.adapter import isolated_descriptor
from strategies.isolation.client import DockerStrategySession, IsolationExecutionError

pytestmark = pytest.mark.external_evidence


@pytest.fixture
def image(pytestconfig):
    value = pytestconfig.getoption("--strategy-sandbox-image")
    if not value:
        pytest.skip("requires a built immutable strategy sandbox image")
    return value


def _frame():
    dates = pd.bdate_range("2025-01-02", periods=8)
    return pd.DataFrame(
        {
            "stock_code": np.repeat(["300001.SZ", "600001.SH"], 8),
            "trade_date": list(dates) * 2,
            "open": np.arange(16, dtype=float) + 10,
            "high": np.arange(16, dtype=float) + 11,
            "low": np.arange(16, dtype=float) + 9,
            "close": np.arange(16, dtype=float) + 10.5,
            "volume": np.full(16, 1000.0),
            "industry": ["tech"] * 8 + ["finance"] * 8,
        }
    )


def test_pit_reference_industry_market_and_cross_section_use_the_original_executor(image):
    from backtest.engines.decision_program_executor import DecisionProgramExecutor
    from core.panel_native import PricePanel
    from strategies.point_in_time import apply_declared_data_inputs

    source = (Path(__file__).resolve().parents[1] / "strategy_library/builtin/offline_smoke.py").read_text(
        encoding="utf-8"
    )
    source = source.replace(
        "np.ones(panel.row_count, dtype=np.float64)",
        'np.asarray(panel.column("profit"), dtype=float) + np.asarray(panel.column("benchmark_close"), dtype=float)',
    )
    source = source.replace("input_names=()", 'input_names=("profit", "benchmark_close")')
    source = source.replace(
        "buy = np.zeros(panel.row_count, dtype=bool)",
        'assert "market_rank" in panel.column_names and "industry_rank" in panel.column_names\n        buy = np.zeros(panel.row_count, dtype=bool)',
    )
    source += """
Strategy.STRATEGY_META = dict(STRATEGY_META,
    use_market_features=True,
    market_rank_specs=[{"feature_col": "score", "rank_col": "market_rank", "pct_col": "market_pct", "count_col": "market_count", "ascending": False}],
    market_aggregate_specs=[{"source_col": "score", "output_col": "market_mean", "agg": "mean"}],
    market_feature_passthrough_cols=["industry"],
    cross_section_transform_specs=[{"source_col": "score", "output_col": "industry_rank", "method": "rank", "group_by": ["industry"]}],
    auxiliary_data_specs=[{"dataset": "fundamentals", "fields": ["profit"]}],
    reference_series_specs=[{"name": "benchmark", "symbol": "399006.SZ", "output_prefix": "benchmark_"}])
"""
    with DockerStrategySession(image=image) as session:
        descriptor = isolated_descriptor(
            source=source, session=session, owner="strategy_library.generated.capability_fixture"
        )
        base = _frame()
        inputs = {
            "auxiliary": {
                "fundamentals": pd.DataFrame(
                    {
                        "stock_code": ["300001.SZ", "600001.SH", "300001.SZ"],
                        "available_at": pd.to_datetime(["2025-01-01", "2025-01-01", "2025-01-20"]),
                        "profit": [1.0, 2.0, 999.0],
                    }
                )
            },
            "references": {
                "399006.SZ": pd.DataFrame(
                    {
                        "trade_date": pd.to_datetime(["2025-01-01", "2025-01-06", "2025-01-20"]),
                        "close": [10.0, 20.0, 999.0],
                    }
                )
            },
        }
        joined = apply_declared_data_inputs(base, descriptor.advanced, inputs)
        assert joined["profit"].max() == 2 and joined["benchmark_close"].max() == 20
        panel = PricePanel.from_frame(joined)
        executor = DecisionProgramExecutor(
            descriptor=descriptor, strategy=descriptor.strategy, spec=descriptor.spec, profile_timing=False, timings={}
        )
        store = executor.compute_features(panel)
        signals = executor.execute_signal_stage(panel, store)
        assert signals is not None
        for name in ("score", "market_rank", "market_pct", "market_count", "market_mean", "industry_rank", "industry"):
            assert name in store.names or name in panel.columns
        np.testing.assert_array_equal(store.column("score"), joined["profit"] + joined["benchmark_close"])


@pytest.mark.parametrize("future", [False, True])
def test_index_and_board_timing_formulas_execute_in_the_real_worker(image, monkeypatch, future):
    from strategies.isolation import timing_adapter

    source = (Path(__file__).resolve().parents[1] / "strategy_library/builtin/offline_smoke.py").read_text(
        encoding="utf-8"
    )
    source += """
from strategies.api import build_index_time_ok, build_board_time_ok
import pandas as pd
def formula(frame):
    return pd.Series(True, index=frame.index, dtype=bool)
def index_timing(self, stock_code):
    return build_index_time_ok(strategy_meta=self.STRATEGY_META, build_index_timing_signal=formula, stock_code=stock_code)
def board_timing(self, board_code):
    return build_board_time_ok(strategy_meta=self.STRATEGY_META, build_board_timing_signal=formula, board_code=board_code)
Strategy.STRATEGY_META = dict(STRATEGY_META, use_index_timing=True, index_code="399006.SZ", use_board_timing=True, board_index_codes=["885001.TI"])
Strategy.build_time_ok = index_timing
Strategy.build_board_time_ok = board_timing
"""
    if future:
        source = source.replace(
            "pd.Series(True, index=frame.index, dtype=bool)",
            "pd.Series(np.arange(len(frame)) == len(frame)-1, index=frame.index, dtype=bool)",
        )
    data = _frame().iloc[:8].drop(columns=["stock_code", "industry"]).reset_index(drop=True)
    monkeypatch.setattr(timing_adapter, "read_index_timing_frame", lambda *args, **kwargs: data.copy())
    monkeypatch.setattr(timing_adapter, "read_board_timing_frame", lambda *args, **kwargs: data.copy())
    with DockerStrategySession(image=image) as session:
        descriptor = isolated_descriptor(
            source=source, session=session, owner="strategy_library.generated.timing_fixture"
        )
        if future:
            with pytest.raises(IsolationExecutionError, match="causality"):
                descriptor.strategy.build_time_ok("")
        else:
            index = descriptor.strategy.build_time_ok("")
            board = descriptor.strategy.build_board_time_ok("885001.TI")
            assert index["time_ok"].tolist() == [True] * 8
            assert board["board_time_ok"].tolist() == [True] * 8
