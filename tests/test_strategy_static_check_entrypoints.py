from __future__ import annotations

from pathlib import Path

import pytest

from tools import strategy_static_check


pytestmark = pytest.mark.unit


VALID_SINGLE_SOURCE = '''
from strategies.api import BaseStrategy, finalize_signals


class Strategy(BaseStrategy):
    STRATEGY_META = {
        "execution_mode": "single",
        "name": "candidate_alpha",
        "hypothesis": "Causal momentum can rank the current symbol.",
        "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        "universe_assumption": {"source": "runtime", "locked": False},
        "validation": {
            "train_period": ["2020-01-01", "2023-12-31"],
            "test_period": ["2024-01-01", "2025-12-31"],
        },
        "expected_market_regimes": ["trend", "range"],
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }

    def build_single_signals(self, df):
        out = df.sort_values("trade_date", kind="mergesort").copy()
        out["score"] = out["close"].pct_change(5).fillna(0.0)
        buy_cond = out["score"].gt(0.0).fillna(False)
        sell_cond = out["score"].lt(0.0).fillna(False)
        return finalize_signals(out, buy_cond, sell_cond)
'''


def _codes(report: dict[str, object]) -> set[str]:
    return {
        str(issue["code"])
        for issue in report["issues"]
        if isinstance(issue, dict) and "code" in issue
    }


def _template_runtime_wrapper_source(
    *,
    runtime_kind: str = "factory",
    runtime_import: str = "from strategies.api import create_template_runtime",
    feature_body: str = "    return _RUNTIME.build_panel_features(panel)",
) -> str:
    runtime_call = (
        """create_template_runtime(
    strategy_meta=STRATEGY_META,
    build_signal_frame=build_signal_frame,
    build_panel_feature_sources=build_panel_feature_sources,
    build_index_timing_signal=build_index_timing_signal,
    build_board_timing_signal=build_board_timing_signal,
)"""
        if runtime_kind == "factory"
        else """TemplateRuntime(
    strategy_meta=STRATEGY_META,
    build_signal_frame_hook=build_signal_frame,
    build_panel_feature_sources_hook=build_panel_feature_sources,
    build_index_timing_signal=build_index_timing_signal,
    build_board_timing_signal=build_board_timing_signal,
)"""
    )
    return f'''{runtime_import}

STRATEGY_META = {{"execution_mode": "panel", "sort_spec": ["-score"]}}

def build_signal_frame(df):
    return None, None, df.copy()

def build_panel_feature_sources(df):
    return df.copy()

def build_index_timing_signal(df):
    return True

def build_board_timing_signal(df):
    return True

_RUNTIME = {runtime_call}

def build_panel_features(panel):
{feature_body}

def build_panel_signals(panel):
    return _RUNTIME.build_panel_signals(panel)
'''


def test_static_check_accepts_current_single_contract() -> None:
    report = strategy_static_check.check_strategy_source(
        VALID_SINGLE_SOURCE,
        strict_authoring=True,
    )

    assert report["ok"] is True, report["issues"]
    assert "build_single_signals" in report["functions"]
    assert report["has_panel_features"] is False
    assert report["has_panel_signals"] is False


def test_static_check_requires_both_panel_hooks() -> None:
    source = '''
STRATEGY_META = {"execution_mode": "panel", "sort_spec": ["-score"]}

def build_panel_features(panel):
    return panel.copy()
'''

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert "missing_function" in _codes(report)


def test_static_check_rejects_global_config_and_removed_meta() -> None:
    source = '''
from config import get_config

STRATEGY_META = {
    "execution_mode": "single",
    "sort_spec": ["-score"],
    "use_market_rank": True,
}

def build_single_signals(df):
    get_config()
    return df.copy()
'''

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert {"forbidden_global_config", "removed_strategy_meta_key"} <= _codes(report)


@pytest.mark.parametrize(
    "expression",
    ['out["close"].shift(-1)', 'out["close"].pct_change(-2)'],
)
def test_static_check_rejects_future_data(expression: str) -> None:
    source = VALID_SINGLE_SOURCE.replace(
        'out["score"] = out["close"].pct_change(5).fillna(0.0)',
        f'out["score"] = {expression}.fillna(0.0)',
    )

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    expected_code = (
        "future_data_shift" if ".shift(" in expression else "future_data_pct_change"
    )
    assert expected_code in _codes(report)


def test_strict_static_check_rejects_strategy_owned_standard_signal_columns() -> None:
    source = VALID_SINGLE_SOURCE.replace(
        "return finalize_signals(out, buy_cond, sell_cond)",
        'out["buy_signal_raw"] = buy_cond\n        return out',
    )

    report = strategy_static_check.check_strategy_source(
        source,
        strict_authoring=True,
    )

    assert report["ok"] is False
    assert "direct_standard_signal_write" in _codes(report)


def test_static_check_cli_reports_current_contract(tmp_path: Path, capsys) -> None:
    path = tmp_path / "candidate.py"
    path.write_text(VALID_SINGLE_SOURCE, encoding="utf-8")

    rc = strategy_static_check.main([str(path), "--strict-authoring"])

    assert rc == 0
    assert '"ok": true' in capsys.readouterr().out


@pytest.mark.parametrize(
    "template_name",
    ["factor_template.py", "iterative_template.py", "template.py"],
)
def test_official_template_runtime_wrappers_do_not_require_local_copy(
    template_name: str,
) -> None:
    template_path = (
        Path(__file__).resolve().parents[1]
        / "strategies"
        / "templates"
        / template_name
    )
    report = strategy_static_check.check_strategy_source(
        template_path.read_text(encoding="utf-8"),
        path=str(template_path),
    )

    assert {"build_panel_features", "build_panel_signals"} <= set(report["functions"])
    assert "signal_hook_without_copy" not in _codes(report), report["issues"]


def test_template_runtime_constructor_wrappers_do_not_require_local_copy() -> None:
    source = _template_runtime_wrapper_source(
        runtime_kind="constructor",
        runtime_import="from strategies.api import TemplateRuntime",
    )

    report = strategy_static_check.check_strategy_source(source)

    assert "signal_hook_without_copy" not in _codes(report), report["issues"]


@pytest.mark.parametrize(
    "feature_body",
    [
        "    return _RUNTIME.build_panel_signals(panel)",
        "    panel = panel\n    return _RUNTIME.build_panel_features(panel)",
        "    return _RUNTIME.build_panel_features(panel=panel)",
    ],
)
def test_copy_warning_requires_an_exact_verified_runtime_delegate(
    feature_body: str,
) -> None:
    report = strategy_static_check.check_strategy_source(
        _template_runtime_wrapper_source(feature_body=feature_body)
    )

    warnings = [
        issue
        for issue in report["issues"]
        if issue["code"] == "signal_hook_without_copy"
    ]
    assert any("build_panel_features()" in issue["message"] for issue in warnings)


def test_copy_warning_does_not_trust_a_local_runtime_factory() -> None:
    source = _template_runtime_wrapper_source(
        runtime_import="""def create_template_runtime(**kwargs):
    return object()
""",
    )

    report = strategy_static_check.check_strategy_source(source)

    assert "signal_hook_without_copy" in _codes(report)
