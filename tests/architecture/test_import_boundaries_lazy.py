from __future__ import annotations

import pytest

from tests.architecture.test_import_boundaries import _run_python_json

pytestmark = pytest.mark.integration


def test_backtest_packages_do_not_eager_load_heavy_submodules() -> None:
    payload = _run_python_json(
        """
import json
import sys

import backtest.allocation
import backtest.netvalue
import backtest.evaluation

print(json.dumps({
    "allocation.allocator": "backtest.allocation.allocator" in sys.modules,
    "allocation.trade_extraction": "backtest.allocation.trade_extraction" in sys.modules,
    "netvalue.merge": "backtest.netvalue.merge" in sys.modules,
    "netvalue.positions": "backtest.netvalue.positions" in sys.modules,
    "evaluation.assess": "backtest.evaluation.assess" in sys.modules,
}))
"""
    )

    assert payload == {
        "allocation.allocator": False,
        "allocation.trade_extraction": False,
        "netvalue.merge": False,
        "netvalue.positions": False,
        "evaluation.assess": False,
    }


def test_backtest_root_package_has_no_compat_reexports() -> None:
    payload = _run_python_json(
        """
import json
import sys

import backtest

print(json.dumps({
    "has_backtest_one_stock": hasattr(backtest, "backtest_one_stock"),
    "has_backtest_all_stocks": hasattr(backtest, "backtest_all_stocks"),
    "has_backtest_results": hasattr(backtest, "backtest_results"),
    "engine_batch": "backtest.runners.batch" in sys.modules,
    "engine_one_stock": "backtest.runners.one_stock" in sys.modules,
    "engine_metrics": "backtest.metrics.engine_metrics" in sys.modules,
}))
"""
    )

    assert payload == {
        "has_backtest_one_stock": False,
        "has_backtest_all_stocks": False,
        "has_backtest_results": False,
        "engine_batch": False,
        "engine_one_stock": False,
        "engine_metrics": False,
    }


def test_backtest_package_lazy_exports_still_resolve_public_names() -> None:
    payload = _run_python_json(
        """
import json
import sys

import backtest.allocation as allocation
import backtest.netvalue as netvalue
import backtest.evaluation as evaluation

_ = allocation.build_trade_segments
_ = netvalue.merge_net_value_result_from_trading_dfs
_ = evaluation.build_assess_summary_from_segments

print(json.dumps({
    "allocation.allocator": "backtest.allocation.allocator" in sys.modules,
    "netvalue.merge": "backtest.netvalue.merge" in sys.modules,
    "evaluation.assess": "backtest.evaluation.assess" in sys.modules,
}))
"""
    )

    assert payload == {"allocation.allocator": True, "netvalue.merge": True, "evaluation.assess": True}


def test_orchestration_import_keeps_mode_specific_modules_lazy() -> None:
    payload = _run_python_json(
        """
import json
import sys

import backtest.orchestration

print(json.dumps({
    "backtest.reporting.artifact_outputs": "backtest.reporting.artifact_outputs" in sys.modules,
    "backtest.broker.runner": "backtest.broker.runner" in sys.modules,
    "backtest.runners.batch": "backtest.runners.batch" in sys.modules,
    "backtest.evaluation.assess": "backtest.evaluation.assess" in sys.modules,
    "backtest.evaluation.topn_signal_segments": "backtest.evaluation.topn_signal_segments" in sys.modules,
    "backtest.netvalue.merge": "backtest.netvalue.merge" in sys.modules,
    "backtest.netvalue.plot": "backtest.netvalue.plot" in sys.modules,
    "backtest.signal.processor": "backtest.signal.processor" in sys.modules,
    "backtest.runners.single": "backtest.runners.single" in sys.modules,
    "strategies.spec": "strategies.spec" in sys.modules,
}))
"""
    )

    assert payload == {
        "backtest.reporting.artifact_outputs": False,
        "backtest.broker.runner": False,
        "backtest.runners.batch": False,
        "backtest.evaluation.assess": False,
        "backtest.evaluation.topn_signal_segments": False,
        "backtest.netvalue.merge": False,
        "backtest.netvalue.plot": False,
        "backtest.signal.processor": False,
        "backtest.runners.single": False,
        "strategies.spec": False,
    }


def test_core_schema_import_stays_lightweight_when_only_contract_layer_is_loaded() -> None:
    payload = _run_python_json(
        """
import json
import os
import sys

os.environ.pop("PYDANTIC_VALIDATE", None)
import core.contracts.schema

print(json.dumps({
    "pandas": "pandas" in sys.modules,
    "core.contracts.validation": "core.contracts.validation" in sys.modules,
    "core.contracts.models": "core.contracts.models" in sys.modules,
    "pydantic": "pydantic" in sys.modules,
}))
"""
    )

    assert payload == {
        "pandas": False,
        "core.contracts.validation": False,
        "core.contracts.models": False,
        "pydantic": False,
    }


def test_dataframe_schema_import_loads_pandas_but_not_pydantic_models_when_validation_disabled() -> None:
    payload = _run_python_json(
        """
import json
import os
import sys

os.environ.pop("PYDANTIC_VALIDATE", None)
import core.frames.schema

print(json.dumps({
    "pandas": "pandas" in sys.modules,
    "core.contracts.validation": "core.contracts.validation" in sys.modules,
    "core.contracts.models": "core.contracts.models" in sys.modules,
    "pydantic": "pydantic" in sys.modules,
}))
"""
    )

    assert payload == {
        "pandas": True,
        "core.contracts.validation": False,
        "core.contracts.models": False,
        "pydantic": False,
    }


def test_validation_path_loads_pydantic_models_only_when_enabled() -> None:
    payload = _run_python_json(
        """
import json
import os
import sys

import pandas as pd

os.environ["PYDANTIC_VALIDATE"] = "1"
from core.contracts.validation import maybe_validate_signal_frame

df = pd.DataFrame({
    "trade_date": ["2024-01-02"],
    "stock_code": ["000001.SZ"],
    "direction": ["buy"],
})
maybe_validate_signal_frame(df, source="test")

print(json.dumps({
    "core.contracts.models": "core.contracts.models" in sys.modules,
    "pydantic": "pydantic" in sys.modules,
}))
"""
    )

    assert payload == {"core.contracts.models": True, "pydantic": True}


def test_core_package_does_not_eager_load_runtime_cache_or_strategy_spec() -> None:
    payload = _run_python_json(
        """
import json
import sys

import core

print(json.dumps({
    "core.caching.runtime_cache": "core.caching.runtime_cache" in sys.modules,
    "strategies.spec": "strategies.spec" in sys.modules,
    "core.contracts.execution": "core.contracts.execution" in sys.modules,
}))
"""
    )

    assert payload == {"core.caching.runtime_cache": False, "strategies.spec": False, "core.contracts.execution": False}


def test_strategy_contract_is_available_only_from_strategies_api() -> None:
    payload = _run_python_json(
        """
import json
import sys

import core
import strategies
import strategies.api

_ = core.get_execution_policy
_ = strategies.api.get_strategy_spec

print(json.dumps({
    "has_runtime_cache_facade": hasattr(core, "RuntimeCache"),
    "has_core_strategy_spec": hasattr(core, "get_strategy_spec"),
    "has_root_strategy_spec": hasattr(strategies, "get_strategy_spec"),
    "core.caching.runtime_cache": "core.caching.runtime_cache" in sys.modules,
    "strategies.spec": "strategies.spec" in sys.modules,
    "core.contracts.execution": "core.contracts.execution" in sys.modules,
}))
"""
    )

    assert payload == {
        "has_runtime_cache_facade": False,
        "has_core_strategy_spec": False,
        "has_root_strategy_spec": False,
        "core.caching.runtime_cache": False,
        "strategies.spec": True,
        "core.contracts.execution": True,
    }
