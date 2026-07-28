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


@pytest.mark.parametrize(
    ("hook_name", "time_series_expression"),
    [
        ("trade_function", 'out["close"].rolling(5).mean()'),
        ("trade_function", 'out["close"].pct_change(5)'),
        ("build_panel_features", 'out["close"].shift(1)'),
        ("build_panel_signals", 'out["close"].rolling(5).mean()'),
    ],
)
def test_strategy_static_check_requires_sort_before_time_series_calls(
    hook_name: str,
    time_series_expression: str,
) -> None:
    panel_hook = "" if hook_name == "trade_function" else f'''
def {hook_name}(panel):
    out = panel.copy()
    out["derived"] = {time_series_expression}
    out = out.sort_values("trade_date").copy()
    return out
'''
    trade_body = (
        f'''    out = df.copy()
    out["derived"] = {time_series_expression}
    out = out.sort_values("trade_date").copy()
    return out'''
        if hook_name == "trade_function"
        else "    return df.copy()"
    )
    source = f'''
def trade_function(df):
{trade_body}
{panel_hook}
'''

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert any(issue["code"] == "rolling_without_trade_date_sort" for issue in report["issues"])


def test_strategy_static_check_accepts_time_series_calls_after_trade_date_sort() -> None:
    source = '''
def trade_function(df):
    out = df.sort_values(["stock_code", "trade_date"]).copy()
    out["return_5"] = out["close"].pct_change(5)
    out["average_5"] = out["close"].rolling(5).mean()
    out["prior_close"] = out["close"].shift(1)
    return out
'''

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert not any(issue["code"] == "rolling_without_trade_date_sort" for issue in report["issues"])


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


@pytest.mark.parametrize(
    ("use_board_timing", "require_board_member", "expected_code"),
    [
        (False, True, "board_membership_requires_explicit_board_codes"),
        (True, True, "board_membership_requires_explicit_board_codes"),
        ("true", "false", "board_timing_requires_explicit_board_codes"),
    ],
)
def test_strategy_static_check_requires_codes_for_each_enabled_board_capability(
    use_board_timing: object,
    require_board_member: object,
    expected_code: str,
) -> None:
    source = f'''
STRATEGY_META = {{
    "sort_spec": ["-score"],
    "use_board_timing": {use_board_timing!r},
    "require_board_member": {require_board_member!r},
    "board_index_codes": [],
}}

def trade_function(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == expected_code for issue in report["issues"])


def test_strategy_static_check_parses_false_board_flag_tokens() -> None:
    source = '''
STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_board_timing": "false",
    "require_board_member": "0",
    "board_index_codes": [],
}

def trade_function(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out
'''

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert not any("explicit_board_codes" in issue["code"] for issue in report["issues"])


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


def test_strategy_static_check_rejects_rank_columns_read_through_dataframe_aliases() -> None:
    source = '''
import pandas as pd

STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": False,
}

def feature_engine(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["score"] = pd.to_numeric(out["close"], errors="coerce")
    return out

def trade_function(df: pd.DataFrame):
    out = feature_engine(df)
    ranked = out.sort_values("trade_date")
    candidate_frame = ranked.copy()
    buy_cond = (candidate_frame["market_rank"] <= 50).fillna(False)
    sell_cond = (candidate_frame["market_pct_rank"] > 0.8).fillna(False)
    return candidate_frame
'''

    report = strategy_static_check.check_strategy_source(source, path="alias_rank.py")

    assert report["ok"] is False
    issue = next(
        issue
        for issue in report["issues"]
        if issue["code"] == "market_rank_column_without_market_features"
    )
    assert "market_rank" in issue["message"]
    assert "market_pct_rank" in issue["message"]


def test_strategy_static_check_ignores_rank_like_keys_read_from_plain_dict() -> None:
    source = '''
import pandas as pd

STRATEGY_META = {
    "sort_spec": ["-score"],
    "use_market_features": False,
}

def trade_function(df: pd.DataFrame):
    out = df.copy()
    metadata = {"market_rank": 5.0}
    copied_metadata = metadata.copy()
    out["score"] = copied_metadata["market_rank"]
    return out
'''

    report = strategy_static_check.check_strategy_source(source, path="dict_rank.py")

    assert report["ok"] is True
    assert not any(
        issue["code"] == "market_rank_column_without_market_features"
        for issue in report["issues"]
    )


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


def test_strategy_static_check_tracks_dataframe_aliases_for_sort_spec_output() -> None:
    source = '''
import pandas as pd

STRATEGY_META = {
    "sort_spec": ["-candidate_priority"],
}

def feature_engine(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["feature_value"] = pd.to_numeric(out["close"], errors="coerce")
    return out

def trade_function(df: pd.DataFrame):
    out = feature_engine(df)
    ranked = out.sort_values("trade_date")
    ranked["candidate_priority"] = ranked["feature_value"].fillna(0.0)
    return ranked
'''

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert not any(
        issue["code"] == "sort_spec_column_not_statically_produced"
        for issue in report["issues"]
    )


def test_strategy_static_check_does_not_treat_dict_subscript_as_dataframe_output() -> None:
    source = '''
import pandas as pd

STRATEGY_META = {
    "sort_spec": ["-candidate_priority"],
}

def build_metadata(frame: pd.DataFrame) -> dict[str, float]:
    metadata = {}
    metadata["candidate_priority"] = float(len(frame))
    return metadata

def trade_function(df: pd.DataFrame):
    out = df.copy()
    metadata = build_metadata(out)
    out["other_score"] = metadata["candidate_priority"]
    return out
'''

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert any(
        issue["code"] == "sort_spec_column_not_statically_produced"
        for issue in report["issues"]
    )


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


def test_strategy_static_check_ignores_standard_signal_keys_on_plain_dict() -> None:
    source = '''
def trade_function(df):
    out = df.sort_values("trade_date").copy()
    diagnostics = {}
    diagnostics["direction"] = "buy"
    diagnostics["buy_signal_raw"] = True
    out["score"] = 1.0
    return out
'''

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is True
    assert not any(issue["code"] == "direct_standard_signal_write" for issue in report["issues"])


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


def _valid_strict_authoring_meta() -> dict[str, object]:
    return {
        "name": "candidate_alpha",
        "hypothesis": "A causal candidate signal can improve same-day TopN selection.",
        "required_fields": ["trade_date", "stock_code", "open", "close"],
        "universe_assumption": {"source": "runtime", "locked": False},
        "validation": {
            "train_period": ["2020-01-01", "2023-12-31"],
            "test_period": ["2024-01-01", "2025-12-31"],
        },
        "expected_market_regimes": ["trend", "range"],
        "sort_spec": ["-score"],
        "portfolio_num_j": 2,
        "portfolio_num_i": 2,
    }


def _strict_candidate_source(meta: dict[str, object]) -> str:
    return f'''\
STRATEGY_META = {meta!r}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df

Strategy = object
'''


def _strict_class_source(meta: dict[str, object], *, extra_methods: str = "") -> str:
    return f'''
from strategies.api import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {meta!r}

    def trade_function(self, df):
        out = df.sort_values("trade_date").copy()
        out["score"] = 1.0
        return out

{extra_methods}
'''


def test_strict_authoring_rejects_non_class_strategy_export() -> None:
    report = strategy_static_check.check_strategy_source(
        _strict_candidate_source(_valid_strict_authoring_meta()),
        strict_authoring=True,
    )

    assert report["ok"] is False
    assert any(issue["code"] == "invalid_strategy_export" for issue in report["issues"])


def test_strict_authoring_accepts_explicit_base_strategy_class() -> None:
    report = strategy_static_check.check_strategy_source(
        _strict_class_source(_valid_strict_authoring_meta()),
        strict_authoring=True,
    )

    assert report["ok"] is True, report["issues"]


def test_strict_authoring_accepts_imported_base_strategy_module_alias() -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
import strategies.api as strategy_api

class Strategy(strategy_api.BaseStrategy):
    STRATEGY_META = {meta!r}

    def trade_function(self, df):
        out = df.sort_values("trade_date").copy()
        out["score"] = 1.0
        return out
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is True, report["issues"]


def test_strict_authoring_rejects_unproven_strategy_class_base() -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
class Strategy(object):
    STRATEGY_META = {meta!r}

    def trade_function(self, df):
        out = df.sort_values("trade_date").copy()
        out["score"] = 1.0
        return out
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "invalid_strategy_class_base" for issue in report["issues"])


@pytest.mark.parametrize(
    "base_setup",
    [
        "",
        '''
from strategies.api import BaseStrategy

class BaseStrategy:
    pass
''',
    ],
)
def test_strict_authoring_rejects_spoofed_base_strategy(base_setup: str) -> None:
    meta = _valid_strict_authoring_meta()
    base_path = "strategies.api.BaseStrategy" if not base_setup else "BaseStrategy"
    source = f'''
{base_setup}

class Strategy({base_path}):
    STRATEGY_META = {meta!r}

    def trade_function(self, df):
        out = df.sort_values("trade_date").copy()
        out["score"] = 1.0
        return out
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "invalid_strategy_class_base" for issue in report["issues"])


def test_strict_authoring_rejects_multiple_strategy_exports() -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
from strategies.api import BaseStrategy

STRATEGY_META = {meta!r}

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def trade_function(self, df):
        out = df.sort_values("trade_date").copy()
        out["score"] = 1.0
        return out

Strategy = object
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "multiple_strategy_exports" for issue in report["issues"])


def test_strict_authoring_rejects_multiple_module_strategy_meta_bindings() -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
from strategies.api import BaseStrategy

STRATEGY_META = {meta!r}
STRATEGY_META = {{}}

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def trade_function(self, df):
        out = df.sort_values("trade_date").copy()
        out["score"] = 1.0
        return out
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(
        issue["code"] == "multiple_strategy_meta_bindings"
        for issue in report["issues"]
    )


def test_strict_authoring_rejects_multiple_class_strategy_meta_bindings() -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
from strategies.api import BaseStrategy

class Strategy(BaseStrategy):
    STRATEGY_META = {meta!r}
    STRATEGY_META = {{}}

    def trade_function(self, df):
        out = df.sort_values("trade_date").copy()
        out["score"] = 1.0
        return out
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(
        issue["code"] == "multiple_strategy_class_meta_bindings"
        for issue in report["issues"]
    )


def test_strict_authoring_rejects_class_meta_that_differs_from_module_contract() -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
from strategies.api import BaseStrategy

STRATEGY_META = {meta!r}

class Strategy(BaseStrategy):
    STRATEGY_META = {{}}

    def trade_function(self, df):
        out = df.sort_values("trade_date").copy()
        out["score"] = 1.0
        return out
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "invalid_strategy_class_meta" for issue in report["issues"])


def test_strict_authoring_requires_enabled_hooks_on_explicit_strategy_class() -> None:
    meta = _valid_strict_authoring_meta()
    meta["use_index_timing"] = True

    report = strategy_static_check.check_strategy_source(
        _strict_class_source(meta),
        strict_authoring=True,
    )

    assert report["ok"] is False
    issue = next(
        issue
        for issue in report["issues"]
        if issue["code"] == "strategy_class_hook_missing"
    )
    assert "build_time_ok" in issue["message"]


@pytest.mark.parametrize("false_token", [False, 0, "0", "false", "no", "off"])
def test_strict_authoring_parses_false_capability_flag_tokens(false_token: object) -> None:
    meta = _valid_strict_authoring_meta()
    meta.update(
        {
            "use_market_features": false_token,
            "use_index_timing": false_token,
            "use_board_timing": false_token,
            "require_board_member": false_token,
            "board_index_codes": [],
        }
    )

    report = strategy_static_check.check_strategy_source(
        _strict_class_source(meta),
        strict_authoring=True,
    )

    assert report["ok"] is True, report["issues"]
    assert not any(issue["code"] == "capability_hook_missing" for issue in report["issues"])
    assert not any("explicit_board_codes" in issue["code"] for issue in report["issues"])


def test_strict_authoring_treats_string_false_market_flag_as_disabled() -> None:
    meta = _valid_strict_authoring_meta()
    meta.update(
        {
            "use_market_features": "false",
            "market_aggregate_specs": [
                {"source_col": "mf_up", "output_col": "market_up", "agg": "mean"}
            ],
        }
    )

    report = strategy_static_check.check_strategy_source(
        _strict_class_source(meta),
        strict_authoring=True,
    )

    assert report["ok"] is False
    assert any(issue["code"] == "disabled_market_features_have_specs" for issue in report["issues"])
    assert not any(issue["code"] == "capability_hook_missing" for issue in report["issues"])


@pytest.mark.parametrize("invalid_flag", [None, 2, "", "sometimes"])
def test_strict_authoring_rejects_invalid_present_capability_flags(invalid_flag: object) -> None:
    meta = _valid_strict_authoring_meta()
    meta["use_market_features"] = invalid_flag

    report = strategy_static_check.check_strategy_source(
        _strict_class_source(meta),
        strict_authoring=True,
    )

    assert report["ok"] is False
    assert any(issue["code"] == "invalid_capability_flag" for issue in report["issues"])


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("portfolio_num_j", "2"),
        ("portfolio_num_i", 2.0),
        ("top_n", "4"),
    ],
)
def test_strict_authoring_requires_positive_integer_literals(
    field: str,
    value: object,
) -> None:
    meta = _valid_strict_authoring_meta()
    meta[field] = value

    report = strategy_static_check.check_strategy_source(
        _strict_class_source(meta),
        strict_authoring=True,
    )

    assert report["ok"] is False
    assert any(
        issue["code"] == "invalid_authoring_integer_literal"
        and field in issue["message"]
        for issue in report["issues"]
    )


def test_strict_authoring_rejects_legacy_private_signal_writer() -> None:
    source = """
STRATEGY_META = {
    "name": "candidate_alpha",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
}

def _finalize_panel_signals(df, buy_cond, sell_cond):
    df["buy_signal_raw"] = buy_cond
    df["direction"] = ""
    df["future_open"] = df["open"].shift(-1)
    return df

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return _finalize_panel_signals(df, df["close"] > df["open"], False)

Strategy = object
"""

    legacy_report = strategy_static_check.check_strategy_source(source)
    strict_report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert legacy_report["ok"] is True
    assert strict_report["ok"] is False
    strict_issues = {
        (issue["code"], issue["severity"])
        for issue in strict_report["issues"]
    }
    assert ("legacy_standard_signal_write", "error") in strict_issues
    assert ("future_data_shift", "error") in strict_issues


@pytest.mark.parametrize(
    "statement",
    [
        'df.loc[:, "buy_signal_raw"] = False',
        'df = df.assign(buy_signal_raw=False)',
        'df.insert(0, "buy_signal_raw", False)',
        'df.eval("buy_signal_raw = False", inplace=True)',
        'df = df.rename(columns={"candidate": "buy_signal_raw"})',
    ],
)
def test_strict_authoring_rejects_dataframe_signal_write_variants(statement: str) -> None:
    source = f'''\
STRATEGY_META = {{
    "name": "candidate_alpha",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
}}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["candidate"] = False
    df["score"] = 1.0
    {statement}
    return df

Strategy = object
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "direct_standard_signal_write" for issue in report["issues"])


@pytest.mark.parametrize(
    ("meta_source", "expected_code"),
    [
        ("", "missing_strategy_meta"),
        (
            '''\
def build_meta():
    return {"name": "candidate_alpha", "sort_spec": ["-score"], "portfolio_num_j": 2, "portfolio_num_i": 2}

STRATEGY_META = build_meta()
''',
            "nonliteral_strategy_meta",
        ),
    ],
)
def test_strict_authoring_requires_literal_strategy_meta(meta_source: str, expected_code: str) -> None:
    source = f'''\
{meta_source}
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df

Strategy = object
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == expected_code for issue in report["issues"])


def test_strict_authoring_rejects_template_identity_and_required_placeholder() -> None:
    source = '''
STRATEGY_META = {
    "name": "template_rule_first_topn",
    "hypothesis": "Rule-based trend, momentum, liquidity, and risk filters can produce auditable TopN candidates.",
    "notes": "__REQUIRED__",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df

Strategy = object
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)
    codes = {issue["code"] for issue in report["issues"]}

    assert report["ok"] is False
    assert "unresolved_authoring_placeholder" in codes
    assert "template_strategy_identity" in codes
    assert "template_strategy_hypothesis" in codes


@pytest.mark.parametrize("hook_body", ["pass", "raise NotImplementedError"])
def test_strict_authoring_rejects_unimplemented_required_hook(hook_body: str) -> None:
    source = f'''\
STRATEGY_META = {{
    "name": "candidate_alpha",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
}}

def trade_function(df):
    {hook_body}

Strategy = object
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "unimplemented_authoring_hook" for issue in report["issues"])


def test_strict_authoring_requires_enabled_capability_hooks() -> None:
    source = '''
STRATEGY_META = {
    "name": "candidate_alpha",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [{
        "feature_col": "mf_score",
        "rank_col": "mf_rank",
        "pct_col": "mf_pct_rank",
        "count_col": "mf_rank_count",
        "ascending": False,
    }],
    "use_index_timing": True,
    "use_board_timing": True,
    "require_board_member": True,
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df

Strategy = object
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)
    missing_messages = [
        issue["message"]
        for issue in report["issues"]
        if issue["code"] == "capability_hook_missing"
    ]

    assert report["ok"] is False
    assert len(missing_messages) == 3
    assert any("build_market_features" in message for message in missing_messages)
    assert any("build_time_ok" in message for message in missing_messages)
    assert any("build_board_time_ok" in message for message in missing_messages)


def test_strict_authoring_rejects_market_specs_when_capability_is_disabled() -> None:
    source = '''
STRATEGY_META = {
    "name": "candidate_alpha",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "use_market_features": False,
    "market_aggregate_specs": [{"source_col": "mf_up", "output_col": "market_up", "agg": "mean"}],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df

Strategy = object
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "disabled_market_features_have_specs" for issue in report["issues"])


def test_strict_authoring_checks_direct_factory_hook_wiring() -> None:
    source = '''
from strategies.api import create_strategy_class

STRATEGY_META = {
    "name": "candidate_alpha",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "use_market_features": True,
    "market_rank_specs": [{
        "feature_col": "mf_score",
        "rank_col": "mf_rank",
        "pct_col": "mf_pct_rank",
        "count_col": "mf_rank_count",
        "ascending": False,
    }],
}

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df

def build_market_features(df):
    return df

def build_panel_signals(panel):
    return panel

Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)
    issue = next(
        issue
        for issue in report["issues"]
        if issue["code"] == "strategy_factory_hook_not_wired"
    )

    assert report["ok"] is False
    assert "build_market_features" in issue["message"]
    assert "build_panel_signals" in issue["message"]


def test_strict_authoring_checks_aliased_direct_factory_wiring() -> None:
    meta = _valid_strict_authoring_meta()
    meta.update(
        {
            "use_market_features": True,
            "market_rank_specs": [
                {
                    "feature_col": "mf_score",
                    "rank_col": "mf_rank",
                    "pct_col": "mf_pct_rank",
                    "count_col": "mf_rank_count",
                    "ascending": False,
                }
            ],
        }
    )
    source = f'''
from strategies.api import create_strategy_class as make_strategy

STRATEGY_META = {meta!r}

def trade_function(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out

def build_market_features(df):
    return df.copy()

Strategy = make_strategy(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)
    issue = next(
        issue
        for issue in report["issues"]
        if issue["code"] == "strategy_factory_hook_not_wired"
    )

    assert report["ok"] is False
    assert "build_market_features" in issue["message"]
    assert not any(issue["code"] == "unverifiable_strategy_export" for issue in report["issues"])


def test_strict_authoring_rejects_dynamic_factory_keyword_wiring() -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
from strategies.api import create_strategy_class

STRATEGY_META = {meta!r}

def trade_function(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out

factory_kwargs = {{
    "trade_function": trade_function,
    "strategy_meta": STRATEGY_META,
}}
Strategy = create_strategy_class(**factory_kwargs)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "dynamic_strategy_factory_wiring" for issue in report["issues"])


@pytest.mark.parametrize(
    ("trade_binding", "meta_binding"),
    [
        ("42", "STRATEGY_META"),
        ("trade_function", "{}"),
        ("None", "STRATEGY_META"),
        ("unknown_trade", "STRATEGY_META"),
    ],
)
def test_strict_authoring_rejects_invalid_direct_factory_bindings(
    trade_binding: str,
    meta_binding: str,
) -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
from strategies.api import create_strategy_class

STRATEGY_META = {meta!r}

def trade_function(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out

Strategy = create_strategy_class(
    trade_function={trade_binding},
    strategy_meta={meta_binding},
)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "strategy_factory_binding_invalid" for issue in report["issues"])


def test_strict_authoring_accepts_direct_factory_callable_aliases() -> None:
    meta = _valid_strict_authoring_meta()
    meta.update(
        {
            "use_market_features": True,
            "market_rank_specs": [
                {
                    "feature_col": "mf_score",
                    "rank_col": "mf_rank",
                    "pct_col": "mf_pct_rank",
                    "count_col": "mf_count",
                    "ascending": False,
                }
            ],
        }
    )
    source = f'''
from strategies.api import create_strategy_class

STRATEGY_META = {meta!r}

def run_model(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out

def make_features(df):
    return df.copy()

Strategy = create_strategy_class(
    trade_function=run_model,
    strategy_meta=STRATEGY_META,
    build_market_features=make_features,
)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is True, report["issues"]
    assert not any(issue["code"] == "missing_function" for issue in report["issues"])


def test_strict_authoring_requires_factory_meta_to_be_module_level() -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
from strategies.api import create_strategy_class

class Metadata:
    STRATEGY_META = {meta!r}

def run_model(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out

Strategy = create_strategy_class(
    trade_function=run_model,
    strategy_meta=STRATEGY_META,
)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "missing_strategy_meta" for issue in report["issues"])


@pytest.mark.parametrize(
    ("import_line", "factory_path"),
    [
        ("import strategies.api as strategy_api", "strategy_api.create_strategy_class"),
        ("from strategies import api as strategy_api", "strategy_api.create_strategy_class"),
    ],
)
def test_strict_authoring_accepts_imported_api_module_aliases(
    import_line: str,
    factory_path: str,
) -> None:
    meta = _valid_strict_authoring_meta()
    source = f'''
{import_line}

STRATEGY_META = {meta!r}

def run_model(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out

Strategy = {factory_path}(
    trade_function=run_model,
    strategy_meta=STRATEGY_META,
)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is True, report["issues"]


@pytest.mark.parametrize(
    "factory_setup",
    [
        '''
def create_strategy_class(**kwargs):
    return object
''',
        "import evil.factory as strategy_factory",
        '''
from strategies.api import create_strategy_class

def create_strategy_class(**kwargs):
    return object
''',
    ],
)
def test_strict_authoring_rejects_spoofed_direct_factories(factory_setup: str) -> None:
    meta = _valid_strict_authoring_meta()
    factory_path = (
        "strategy_factory.create_strategy_class"
        if "evil.factory" in factory_setup
        else "create_strategy_class"
    )
    source = f'''
{factory_setup}

STRATEGY_META = {meta!r}

def trade_function(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out

Strategy = {factory_path}(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "unverifiable_strategy_export" for issue in report["issues"])


def test_strict_authoring_rejects_unknown_capability_hook_binding() -> None:
    meta = _valid_strict_authoring_meta()
    meta.update(
        {
            "use_market_features": True,
            "market_rank_specs": [
                {
                    "feature_col": "mf_score",
                    "rank_col": "mf_rank",
                    "pct_col": "mf_pct_rank",
                    "count_col": "mf_count",
                    "ascending": False,
                }
            ],
        }
    )
    source = f'''
from strategies.api import create_strategy_class

STRATEGY_META = {meta!r}

def trade_function(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out

def build_market_features(df):
    return df.copy()

Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_market_features=unknown_hook,
)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == "strategy_factory_binding_invalid" for issue in report["issues"])


def test_strict_authoring_propagates_through_files_and_cli(tmp_path, capsys) -> None:
    path = tmp_path / "candidate.py"
    path.write_text(
        '''
def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df

Strategy = object
''',
        encoding="utf-8",
    )

    legacy_payload = strategy_static_check.check_strategy_files([path])
    strict_payload = strategy_static_check.check_strategy_files([path], strict_authoring=True)
    return_code = strategy_static_check.main([str(path), "--strict-authoring"])

    assert legacy_payload["ok"] is True
    assert strict_payload["ok"] is False
    assert return_code == 1
    assert '"ok": false' in capsys.readouterr().out


def test_strict_authoring_rejects_not_implemented_in_any_module_function() -> None:
    source = '''
STRATEGY_META = {
    "name": "candidate_alpha",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
}

def experimental_feature(df):
    raise NotImplementedError("replace this stub")

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df

Strategy = object
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(
        issue["code"] == "unimplemented_module_function"
        and "experimental_feature" in issue["message"]
        for issue in report["issues"]
    )


def _strict_template_runtime_candidate_source(
    *,
    runtime_setup: str = "from strategies.api import create_template_runtime",
    runtime_call: str = "",
    runtime_suffix: str = "",
    trade_function_source: str = "",
    panel_function: str = "",
    strategy_factory_args: str = "",
) -> str:
    meta = _valid_strict_authoring_meta()
    resolved_runtime_call = runtime_call or '''create_template_runtime(
    strategy_meta=STRATEGY_META,
    build_strategy_signals=build_strategy_signals,
    build_market_features_hook=build_market_features_hook,
    build_index_timing_signal=build_index_timing_signal,
    build_board_timing_signal=build_board_timing_signal,
)'''
    resolved_trade_function = trade_function_source or '''def trade_function(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out
'''
    return f'''
{runtime_setup}

STRATEGY_META = {meta!r}

def build_strategy_signals(df):
    return None, None, df

def build_market_features_hook(df):
    return df.copy()

def build_index_timing_signal(df):
    return True

def build_board_timing_signal(df):
    return True

{resolved_trade_function}

{panel_function}

_RUNTIME = {resolved_runtime_call}
{runtime_suffix}

Strategy = _RUNTIME.create_strategy_class(
    {strategy_factory_args}
)
'''


def test_strict_authoring_accepts_aliased_template_runtime_and_panel_hook() -> None:
    source = _strict_template_runtime_candidate_source(
        runtime_setup="import strategies.api as strategy_api",
        runtime_call='''strategy_api.create_template_runtime(
    strategy_meta=STRATEGY_META,
    build_strategy_signals=build_strategy_signals,
    build_market_features_hook=build_market_features_hook,
    build_index_timing_signal=build_index_timing_signal,
    build_board_timing_signal=build_board_timing_signal,
)''',
        panel_function='''def make_panel_features(panel):
    return panel.copy()
''',
        strategy_factory_args="build_panel_features=make_panel_features,",
    )

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is True, report["issues"]


def test_static_check_accepts_verified_template_runtime_trade_delegation_without_copy() -> None:
    source = _strict_template_runtime_candidate_source(
        trade_function_source='''def trade_function(df):
    return _RUNTIME.trade_function(df)
''',
    )

    for strict_authoring in (False, True):
        report = strategy_static_check.check_strategy_source(
            source,
            strict_authoring=strict_authoring,
        )

        assert not any(
            issue["code"] == "trade_function_without_copy"
            for issue in report["issues"]
        ), report["issues"]


def test_static_check_does_not_trust_unverified_runtime_trade_delegation() -> None:
    source = _strict_template_runtime_candidate_source(
        runtime_setup='''def create_template_runtime(**kwargs):
    return object()
''',
        trade_function_source='''def trade_function(df):
    return _RUNTIME.trade_function(df)
''',
    )

    report = strategy_static_check.check_strategy_source(source)

    assert any(
        issue["code"] == "trade_function_without_copy"
        for issue in report["issues"]
    )


@pytest.mark.parametrize(
    ("source", "expected_code"),
    [
        (
            _strict_template_runtime_candidate_source(
                runtime_setup='''def create_template_runtime(**kwargs):
    return object()
''',
            ),
            "unverifiable_template_runtime",
        ),
        (
            _strict_template_runtime_candidate_source(
                runtime_call='''create_template_runtime(
    strategy_meta={},
    build_strategy_signals=build_strategy_signals,
    build_market_features_hook=build_market_features_hook,
    build_index_timing_signal=build_index_timing_signal,
    build_board_timing_signal=build_board_timing_signal,
)''',
            ),
            "template_runtime_binding_invalid",
        ),
        (
            _strict_template_runtime_candidate_source(
                runtime_call='''create_template_runtime(
    strategy_meta=STRATEGY_META,
    build_strategy_signals=build_strategy_signals,
    build_market_features_hook=build_market_features_hook,
    build_index_timing_signal=build_index_timing_signal,
)''',
            ),
            "template_runtime_hook_not_wired",
        ),
        (
            _strict_template_runtime_candidate_source(
                runtime_suffix="_RUNTIME = object()",
            ),
            "template_runtime_binding_count_invalid",
        ),
        (
            _strict_template_runtime_candidate_source(
                runtime_call='''create_template_runtime(**dict(
    strategy_meta=STRATEGY_META,
    build_strategy_signals=build_strategy_signals,
    build_market_features_hook=build_market_features_hook,
    build_index_timing_signal=build_index_timing_signal,
    build_board_timing_signal=build_board_timing_signal,
))''',
            ),
            "dynamic_template_runtime_wiring",
        ),
    ],
)
def test_strict_authoring_rejects_unverifiable_template_runtime_wiring(
    source: str,
    expected_code: str,
) -> None:
    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert report["ok"] is False
    assert any(issue["code"] == expected_code for issue in report["issues"])


@pytest.mark.parametrize("wire_panel_hook", [False, True])
def test_strict_authoring_understands_template_runtime_panel_wiring(wire_panel_hook: bool) -> None:
    panel_keyword = "build_panel_features=build_panel_features," if wire_panel_hook else ""
    meta = _valid_strict_authoring_meta()
    meta.update(
        {
            "use_market_features": True,
            "market_rank_specs": [
                {
                    "feature_col": "mf_score",
                    "rank_col": "mf_rank",
                    "pct_col": "mf_pct_rank",
                    "count_col": "mf_rank_count",
                    "ascending": False,
                }
            ],
        }
    )
    source = f'''
from strategies.api import create_template_runtime

STRATEGY_META = {meta!r}

def build_strategy_signals(df):
    return None, None, df

def build_market_features_hook(df):
    return df.copy()

def build_index_timing_signal(df):
    return True

def build_board_timing_signal(df):
    return True

def trade_function(df):
    df = df.sort_values("trade_date").copy()
    df["score"] = 1.0
    return df

def build_panel_features(panel):
    return panel.copy()

_RUNTIME = create_template_runtime(
    strategy_meta=STRATEGY_META,
    build_strategy_signals=build_strategy_signals,
    build_market_features_hook=build_market_features_hook,
    build_index_timing_signal=build_index_timing_signal,
    build_board_timing_signal=build_board_timing_signal,
)

Strategy = _RUNTIME.create_strategy_class(
    {panel_keyword}
)
'''

    report = strategy_static_check.check_strategy_source(source, strict_authoring=True)
    wiring_issues = [
        issue
        for issue in report["issues"]
        if issue["code"] == "strategy_factory_hook_not_wired"
    ]

    assert report["ok"] is wire_panel_hook
    if wire_panel_hook:
        assert wiring_issues == []
    else:
        assert len(wiring_issues) == 1
        assert "build_panel_features" in wiring_issues[0]["message"]
        assert "strategy_meta" not in wiring_issues[0]["message"]


def test_strict_authoring_reuses_runtime_schema_for_invalid_risk_type() -> None:
    meta = _valid_strict_authoring_meta()
    meta["risk_control"] = {"enable_nv": "not-a-bool"}
    source = _strict_candidate_source(meta)

    legacy_report = strategy_static_check.check_strategy_source(source)
    strict_report = strategy_static_check.check_strategy_source(source, strict_authoring=True)
    schema_issue = next(
        issue
        for issue in strict_report["issues"]
        if issue["code"] == "invalid_strategy_meta_schema"
    )

    assert legacy_report["ok"] is True
    assert strict_report["ok"] is False
    assert "risk.enable_nv" in schema_issue["message"]
    assert "Traceback" not in schema_issue["message"]


def test_strict_authoring_reuses_runtime_schema_for_invalid_market_spec() -> None:
    meta = _valid_strict_authoring_meta()
    meta.update(
        {
            "use_market_features": True,
            "market_rank_specs": [{"feature_col": "mf_score"}],
        }
    )

    report = strategy_static_check.check_strategy_source(
        _strict_candidate_source(meta),
        strict_authoring=True,
    )
    schema_issue = next(
        issue
        for issue in report["issues"]
        if issue["code"] == "invalid_strategy_meta_schema"
    )

    assert report["ok"] is False
    assert "market_rank_specs[0]" in schema_issue["message"]
    assert "Traceback" not in schema_issue["message"]


@pytest.mark.parametrize(
    "reserved_declaration",
    [
        {
            "market_rank_specs": [
                {
                    "feature_col": "close",
                    "rank_col": "mf_rank",
                    "pct_col": "mf_pct_rank",
                    "count_col": "mf_count",
                    "ascending": False,
                }
            ]
        },
        {
            "market_aggregate_specs": [
                {"source_col": "direction", "output_col": "market_up", "agg": "mean"}
            ]
        },
        {"market_feature_passthrough_cols": ["trade_date"]},
    ],
)
def test_strict_authoring_rejects_reserved_market_feature_columns(
    reserved_declaration: dict[str, object],
) -> None:
    meta = _valid_strict_authoring_meta()
    meta["use_market_features"] = True
    meta.update(reserved_declaration)

    report = strategy_static_check.check_strategy_source(
        _strict_class_source(meta),
        strict_authoring=True,
    )

    assert report["ok"] is False
    schema_issue = next(
        issue
        for issue in report["issues"]
        if issue["code"] == "invalid_strategy_meta_schema"
    )
    assert "框架保留列" in schema_issue["message"]


def test_strict_authoring_rejects_out_of_order_risk_thresholds() -> None:
    meta = _valid_strict_authoring_meta()
    meta["risk_control"] = {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.20,
        "danger_dd": -0.10,
        "lock_dd": -0.30,
    }

    report = strategy_static_check.check_strategy_source(
        _strict_candidate_source(meta),
        strict_authoring=True,
    )

    assert report["ok"] is False
    assert any(issue["code"] == "invalid_risk_thresholds" for issue in report["issues"])


def test_strict_authoring_promotes_missing_research_contract_to_errors() -> None:
    source = _strict_candidate_source(
        {
            "sort_spec": ["-score"],
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
        }
    )

    legacy_report = strategy_static_check.check_strategy_source(source)
    strict_report = strategy_static_check.check_strategy_source(source, strict_authoring=True)
    strict_issues = {
        issue["code"]: issue["severity"]
        for issue in strict_report["issues"]
    }

    assert legacy_report["ok"] is True
    assert strict_report["ok"] is False
    for code in (
        "missing_strategy_name",
        "missing_hypothesis",
        "missing_required_fields",
        "missing_universe_assumption",
        "missing_expected_market_regimes",
        "missing_validation_plan",
    ):
        assert strict_issues[code] == "error"


@pytest.mark.parametrize(
    ("validation", "expected_code"),
    [
        (
            {
                "train_period": ["2020-01-01"],
                "test_period": ["2024-01-01", "2025-01-01"],
            },
            "invalid_train_period",
        ),
        (
            {"train_period": ["2020-01-01", "2023-12-31"]},
            "missing_test_period",
        ),
    ],
)
def test_strict_authoring_rejects_invalid_or_missing_validation_dates(
    validation: dict[str, object],
    expected_code: str,
) -> None:
    meta = _valid_strict_authoring_meta()
    meta["validation"] = validation

    report = strategy_static_check.check_strategy_source(
        _strict_candidate_source(meta),
        strict_authoring=True,
    )
    issue = next(issue for issue in report["issues"] if issue["code"] == expected_code)

    assert report["ok"] is False
    assert issue["severity"] == "error"


@pytest.mark.parametrize(
    ("validation", "expected_code"),
    [
        (
            {
                "train_period": ["2020-02-30", "2023-12-31"],
                "test_period": ["2024-01-01", "2025-01-01"],
            },
            "invalid_train_period",
        ),
        (
            {
                "train_period": ["2020-01-01", "2023-12-31"],
                "test_period": ["2025-01-01", "2024-01-01"],
            },
            "invalid_test_period",
        ),
        (
            {
                "train_period": ["2020-01-01", "2024-01-01"],
                "test_period": ["2024-01-01", "2025-01-01"],
            },
            "overlapping_validation_periods",
        ),
        (
            {
                "train_period": ["20200101", "2023-12-31"],
                "test_period": ["2024-01-01", "2025-01-01"],
            },
            "invalid_train_period",
        ),
    ],
)
def test_strict_authoring_validates_date_format_order_and_separation(
    validation: dict[str, object],
    expected_code: str,
) -> None:
    meta = _valid_strict_authoring_meta()
    meta["validation"] = validation
    source = _strict_class_source(meta)

    legacy_report = strategy_static_check.check_strategy_source(source)
    strict_report = strategy_static_check.check_strategy_source(source, strict_authoring=True)

    assert legacy_report["ok"] is True
    assert strict_report["ok"] is False
    assert any(issue["code"] == expected_code for issue in strict_report["issues"])
