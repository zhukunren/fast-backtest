from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.result import CurveMetrics
from config import get_config
import core.logging as core_logging
from core.execution_policy import get_execution_policy
from tests_support.run_result_factory import curve_result
from tools.multi_strategy_backtest import BatchRuntimeOptions, run_one


_MODULE = "strategy_library.generated.alpha"


def _runtime_options() -> BatchRuntimeOptions:
    return BatchRuntimeOptions(
        write_run_metadata=False,
        write_running_metadata=False,
        write_logs=True,
        git_snapshot=None,
    )


def _completed_result():
    return curve_result(
        equity_curve=pd.DataFrame({"sum_net_value": [1.05]}),
        metrics=CurveMetrics(
            final_net_value=1.05,
            max_drawdown=0.02,
            actual_segment_trade_count=2,
            actual_segment_avg_trade_return=0.01,
            actual_segment_win_rate=0.5,
        ),
        signal_stock_count=2,
    )


@pytest.mark.parametrize(
    ("failure_phase", "expected_status"),
    [
        (None, "completed"),
        ("load", "load_failed"),
        ("spec", "config_failed"),
        ("run", "failed"),
    ],
)
def test_run_one_closes_owned_logger_exactly_once_on_all_result_paths(
    tmp_path,
    failure_phase,
    expected_status,
):
    base_cfg = get_config(reload=True)
    base_policy = get_execution_policy(base_cfg)
    out_root = tmp_path / "alpha"
    owned_logger = object()
    strategy = SimpleNamespace(trade_function=lambda df: df)

    def _load_strategy(_module):
        if failure_phase == "load":
            raise ValueError("load failed")
        return strategy

    def _get_specs(*, module):
        assert module is strategy
        if failure_phase == "spec":
            raise ValueError("spec failed")
        return {"top_n": 1}, {"enable_nv": False}

    def _run_backtest(*args, **kwargs):
        if failure_phase == "run":
            raise RuntimeError("run failed")
        return _completed_result()

    with (
        patch("tools.multi_strategy_backtest.prepare_env", return_value=out_root),
        patch("tools.multi_strategy_backtest.reset_runtime_state"),
        patch("tools.multi_strategy_backtest.get_run_logger", return_value=owned_logger) as get_logger,
        patch.object(core_logging, "close_run_logger") as close_logger,
        patch("tools.multi_strategy_backtest.load_strategy", side_effect=_load_strategy),
        patch("tools.multi_strategy_backtest.get_strategy_runtime_specs", side_effect=_get_specs),
        patch("tools.multi_strategy_backtest.run_backtest", side_effect=_run_backtest),
    ):
        result = run_one(
            _MODULE,
            base_cfg=base_cfg,
            base_execution_policy=base_policy,
            base_output=tmp_path,
            cleanup_output=False,
            runtime_options=_runtime_options(),
        )

    assert result.status == expected_status
    get_logger.assert_called_once()
    close_logger.assert_called_once_with(owned_logger)


def test_run_one_preserves_result_and_cleanup_when_logger_close_raises(tmp_path):
    base_cfg = get_config(reload=True)
    base_policy = get_execution_policy(base_cfg)
    out_root = tmp_path / "alpha"
    owned_logger = object()

    with (
        patch("tools.multi_strategy_backtest.prepare_env", return_value=out_root),
        patch("tools.multi_strategy_backtest.reset_runtime_state"),
        patch("tools.multi_strategy_backtest.get_run_logger", return_value=owned_logger),
        patch(
            "core.logging.close_run_logger",
            side_effect=RuntimeError("close failed"),
        ) as close_logger,
        patch(
            "tools.multi_strategy_backtest.load_strategy",
            side_effect=ValueError("load failed"),
        ),
        patch("tools.multi_strategy_backtest.clear_runtime_cache") as clear_cache,
        patch("tools.multi_strategy_backtest._remove_path") as remove_path,
    ):
        result = run_one(
            _MODULE,
            base_cfg=base_cfg,
            base_execution_policy=base_policy,
            base_output=tmp_path,
            cleanup_output=True,
            runtime_options=_runtime_options(),
        )

    assert result.status == "load_failed"
    assert result.error == "load failed"
    close_logger.assert_called_once_with(owned_logger)
    clear_cache.assert_called_once()
    remove_path.assert_called_once_with(out_root)


def test_run_one_does_not_mask_unhandled_error_when_logger_close_raises(tmp_path):
    base_cfg = get_config(reload=True)
    base_policy = get_execution_policy(base_cfg)
    out_root = tmp_path / "alpha"
    owned_logger = object()
    strategy = SimpleNamespace(trade_function=lambda df: df)

    class _InvalidResult:
        @property
        def payload(self):
            raise ValueError("invalid result payload")

    with (
        patch("tools.multi_strategy_backtest.prepare_env", return_value=out_root),
        patch("tools.multi_strategy_backtest.reset_runtime_state"),
        patch("tools.multi_strategy_backtest.get_run_logger", return_value=owned_logger),
        patch(
            "core.logging.close_run_logger",
            side_effect=RuntimeError("close failed"),
        ) as close_logger,
        patch("tools.multi_strategy_backtest.load_strategy", return_value=strategy),
        patch(
            "tools.multi_strategy_backtest.get_strategy_runtime_specs",
            return_value=({"top_n": 1}, {"enable_nv": False}),
        ),
        patch("tools.multi_strategy_backtest.run_backtest", return_value=_InvalidResult()),
        patch("tools.multi_strategy_backtest.clear_runtime_cache") as clear_cache,
        patch("tools.multi_strategy_backtest._remove_path") as remove_path,
    ):
        with pytest.raises(ValueError, match="invalid result payload"):
            run_one(
                _MODULE,
                base_cfg=base_cfg,
                base_execution_policy=base_policy,
                base_output=tmp_path,
                cleanup_output=True,
                runtime_options=_runtime_options(),
            )

    close_logger.assert_called_once_with(owned_logger)
    clear_cache.assert_called_once()
    remove_path.assert_called_once_with(out_root)
