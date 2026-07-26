from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.strategy_static_check as strategy_static_check  # noqa: E402


pytestmark = pytest.mark.unit


def test_strategy_static_check_rejects_forbidden_get_config() -> None:
    source = """
from config import get_config

def trade_function(df):
    cfg = get_config()
    df = df.copy()
    df["direction"] = ""
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is False
    assert any(issue["code"] == "forbidden_global_config" for issue in report["issues"])


def test_strategy_static_check_rejects_removed_market_rank_switch() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_market_rank": True,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is False
    assert any(issue["code"] == "removed_strategy_meta_key" for issue in report["issues"])


def test_strategy_static_check_rejects_removed_market_feature_field_names() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_market_features": True,
    "market_rank_feature_col": "score",
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is False
    assert any(
        issue["code"] == "removed_strategy_meta_key" and "market_rank_feature_col" in issue["message"]
        for issue in report["issues"]
    )


def test_strategy_static_check_warns_when_strategy_limits_are_exceeded() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}
STRATEGY_LIMITS = {
    "max_indicators": 2,
    "max_conditions": 2,
    "max_rolling_window": 250,
    "max_rolling_calls": 1,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["a0"] = df["close"].rolling(500).mean()
    df["a1"] = df["close"].rolling(5).mean()
    df["a2"] = df["close"].rolling(10).mean()
    df["score"] = df["a0"].fillna(0)
    buy_cond = (df["a0"] > 0) & (df["a1"] > 0) & (df["a2"] > 0)
    sell_cond = df["score"] < 0
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")
    codes = {issue["code"] for issue in report["issues"]}

    assert report["ok"] is True
    assert "complexity_rolling_window_exceeds_limit" in codes
    assert "complexity_rolling_calls_exceeds_limit" in codes
    assert "complexity_indicator_count_exceeds_limit" in codes
    assert "complexity_condition_count_exceeds_limit" in codes


def test_strategy_static_check_accepts_panel_template_shape() -> None:
    source = """
def build_panel_features(panel):
    panel = panel.sort_values(["stock_code", "trade_date"]).copy()
    panel["ma5"] = panel.groupby("stock_code")["close"].transform(lambda s: s.rolling(5).mean())
    return panel

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    buy_cond = (df["ma5"] > 1).fillna(False)
    sell_cond = (df["ma5"] < 1).fillna(False)
    return apply_guardrails(df, buy_cond, sell_cond, ["-ma5"])
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert report["has_panel_features"] is True


def test_strategy_static_check_rejects_future_shift_and_negative_pct_change() -> None:
    source = """
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = df["close"].shift(periods=-1) + df["close"].pct_change(periods=-5)
    buy_cond = df["score"] > 0
    sell_cond = df["score"] < 0
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    codes = {issue["code"] for issue in report["issues"]}
    assert "future_data_shift" in codes
    assert "future_data_pct_change" in codes


def test_strategy_static_check_rejects_centered_rolling() -> None:
    source = """
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = df["close"].rolling(5, center=True).mean()
    buy_cond = df["score"] > 0
    sell_cond = df["score"] < 0
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "future_data_centered_rolling" for issue in report["issues"])


def test_strategy_static_check_accepts_indirect_call_nodes() -> None:
    source = """
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    buy_cond = (lambda value: value)(df["close"] > 0).fillna(False)
    sell_cond = (lambda value: value)(df["close"] <= 0).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True


def test_strategy_static_check_rejects_board_timing_without_explicit_board_codes() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_board_timing": True,
    "require_board_member": False,
    "board_index_codes": [],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "board_timing_requires_explicit_board_codes" for issue in report["issues"])


def test_strategy_static_check_rejects_market_features_without_rank_specs() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": True,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "market_features_missing_rank_specs" for issue in report["issues"])


def test_strategy_static_check_rejects_rank_columns_when_market_features_disabled() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": False,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["market_rank"] <= 50).fillna(False)
    sell_cond = (df["market_pct_rank"] > 0.8).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is False
    assert any(issue["code"] == "market_rank_column_without_market_features" for issue in report["issues"])


def test_strategy_static_check_allows_locally_generated_rank_columns_when_market_features_disabled() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["+local_rank"],
    "use_market_features": False,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["local_rank"] = df["close"].rank()
    buy_cond = (df["local_rank"] <= 50).fillna(False)
    sell_cond = (df["local_rank"] > 80).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is True
    assert not any(issue["code"] == "market_rank_column_without_market_features" for issue in report["issues"])


def test_strategy_static_check_warns_when_market_rank_source_uses_score() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "score",
            "rank_col": "market_rank",
            "pct_col": "market_pct_rank",
            "count_col": "market_rank_count",
            "ascending": False,
        }
    ],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is True
    assert any(issue["code"] == "market_rank_feature_col_uses_final_score" for issue in report["issues"])


def test_strategy_static_check_warns_when_threshold_compares_score() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-score"],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = df["close"].pct_change(20).fillna(0)
    buy_threshold = 0.7
    sell_threshold = 0.35
    buy_cond = (df["score"] >= buy_threshold).fillna(False)
    sell_cond = (df["score"] <= sell_threshold).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source, path="demo.py")

    assert report["ok"] is True
    assert any(issue["code"] == "threshold_compares_final_score" for issue in report["issues"])


def test_strategy_static_check_warns_when_sort_spec_column_is_not_produced() -> None:
    source = """
STRATEGY_META = {
    "sort_spec": ["-missing_score"],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert any(issue["code"] == "sort_spec_column_not_statically_produced" for issue in report["issues"])


def test_strategy_static_check_accepts_expected_editable_layout() -> None:
    source = '''
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    # <editable id="factor_engine">
    df["factor"] = df["close"].pct_change(20)
    # </editable>
    # <editable id="ranking">
    df["score"] = df["factor"].fillna(0)
    # </editable>
    # <editable id="signal">
    buy_cond = (df["score"] > 0).fillna(False)
    sell_cond = (df["score"] < 0).fillna(False)
    # </editable>
    return df
'''

    report = strategy_static_check.check_strategy_source(
        source,
        expected_editables=("factor_engine", "ranking", "signal"),
    )

    assert report["ok"] is True
    assert not any(issue["code"] == "editable_layout_mismatch" for issue in report["issues"])


def test_strategy_static_check_rejects_unexpected_editable_layout() -> None:
    source = '''
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    # <editable id="ranking">
    df["score"] = 1.0
    # </editable>
    # <editable id="signal">
    buy_cond = (df["score"] > 0).fillna(False)
    sell_cond = (df["score"] < 0).fillna(False)
    # </editable>
    return df
'''

    report = strategy_static_check.check_strategy_source(
        source,
        expected_editables=("factor_engine", "ranking", "signal"),
    )

    assert report["ok"] is False
    assert any(issue["code"] == "editable_layout_mismatch" for issue in report["issues"])


def test_strategy_static_check_rejects_direct_standard_signal_writes_outside_guardrails() -> None:
    source = """
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    df["buy_signal_raw"] = df["close"] > df["open"]
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "direct_standard_signal_write" for issue in report["issues"])


def test_strategy_static_check_rejects_local_finalize_signals_writer() -> None:
    source = """
def finalize_signals(df, buy_cond, sell_cond):
    df["buy_signal_raw"] = buy_cond
    df["sell_signal_raw"] = sell_cond
    df["direction"] = ""
    return df

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = (df["close"] > df["open"]).fillna(False)
    sell_cond = (df["close"] < df["open"]).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "direct_standard_signal_write" for issue in report["issues"])


def test_strategy_static_check_warns_when_conditions_not_fillna_false() -> None:
    source = """
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    buy_cond = df["close"] > df["open"]
    sell_cond = df["close"] < df["open"]
    return df
"""

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert any(issue["code"] == "condition_without_fillna_false" for issue in report["issues"])
