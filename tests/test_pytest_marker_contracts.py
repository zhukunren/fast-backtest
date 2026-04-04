from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


pytestmark = pytest.mark.unit


EXPECTED_MARKERS = {
    "tests/test_ai_client_factory.py": "unit",
    "tests/test_application_assess_summary.py": "unit",
    "tests/test_application_diagnostics.py": "integration",
    "tests/test_backtest_executor_diagnostics.py": "integration",
    "tests/test_broker_edge_regressions.py": "integration",
    "tests/test_broker_plan.py": "integration",
    "tests/test_broker_portfolio_allocator.py": "unit",
    "tests/test_broker_same_day_rebuy.py": "integration",
    "tests/test_broker_slippage_cost.py": "unit",
    "tests/test_broker_weighting_merge.py": "integration",
    "tests/test_config_validation.py": "unit",
    "tests/test_engine_helpers_copy_on_write.py": "unit",
    "tests/test_engine_metrics_summary_only.py": "unit",
    "tests/test_engine_one_stock.py": "unit",
    "tests/test_net_value_positions_close_jit.py": "unit",
    "tests/test_net_value_positions_next_open.py": "unit",
    "tests/test_no_signals.py": "integration",
    "tests/test_offline_smoke.py": "e2e",
    "tests/test_e2e_smoke_single_mode.py": "e2e",
    "tests/test_import_boundaries.py": "integration",
    "tests/test_runtime_cache_boundaries.py": "integration",
    "tests/test_net_value_merge.py": "integration",
    "tests/test_signal_precheck.py": "unit",
    "tests/test_signal_payload_extra_columns.py": "unit",
    "tests/test_signal_processor_topn.py": "integration",
    "tests/test_segment_contracts.py": "unit",
    "tests/test_segment_order.py": "unit",
    "tests/test_topn_signal_segments.py": "integration",
    "tests/test_strategy_validation_service.py": "integration",
    "tests/test_state_machine.py": "unit",
    "tests/test_tool_entrypoints.py": "unit",
    "tests/test_topn_trade_segments_summary.py": "integration",
    "tests/test_trade_return_consistency.py": "unit",
    "tests/test_trading_allocator_basic.py": "integration",
    "tests/test_web_execution.py": "unit",
    "tests/test_web_exporter.py": "integration",
    "tests/test_web_session_exports.py": "integration",
    "web/tests/test_library_regressions.py": "integration",
}


@pytest.mark.parametrize(
    ("relative_path", "marker"),
    sorted(EXPECTED_MARKERS.items(), key=lambda item: item[0].casefold()),
)
def test_curated_test_modules_keep_expected_primary_markers(relative_path: str, marker: str) -> None:
    text = (ROOT / relative_path).read_text(encoding="utf-8")
    pattern = re.compile(rf"pytestmark\s*=.*pytest\.mark\.{re.escape(marker)}\b", re.S)
    assert pattern.search(text), f"{relative_path} should declare pytest.mark.{marker}"
