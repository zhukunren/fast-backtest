from __future__ import annotations

from pathlib import Path

import pytest

from tools import strategy_static_check


pytestmark = pytest.mark.unit


VALID_SINGLE_SOURCE = '''
from strategies.api import BaseStrategy, finalize_signals


STRATEGY_META = {
    "strategy_contract_version": "2.0",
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


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def build_single_signals(self, df):
        out = df.sort_values("trade_date", kind="mergesort").copy()
        out["score"] = out["close"].pct_change(5).fillna(0.0)
        buy_cond = out["score"].gt(0.0).fillna(False)
        sell_cond = out["score"].lt(0.0).fillna(False)
        return finalize_signals(out, buy_cond, sell_cond)
'''


VALID_PANEL_SOURCE = '''
import numpy as np
from backtest.panel_native import FeatureBatch, SignalBatch
from strategies.base import BaseStrategy

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel):
        return FeatureBatch(columns={})

    def compute_signals(self, panel):
        return SignalBatch(
            buy_raw=np.zeros(panel.row_count, dtype=bool),
            sell_raw=np.zeros(panel.row_count, dtype=bool),
            columns={"score": np.zeros(panel.row_count)},
        )
'''


VALID_DYNAMIC_TARGET_SOURCE = '''
import numpy as np
from backtest.panel_native import FeatureBatch
from strategies.base import BaseStrategy

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "portfolio_construction": {
        "mode": "target_weight",
        "allocation_method": "custom",
        "normalize_weights": False,
    },
}

class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel):
        return FeatureBatch(columns={"eligible": np.ones(panel.row_count, dtype=bool)})

    def build_target_weights(self, context):
        return {"AAA.SZ": 0.3}
'''


INDEPENDENT_PANEL_SOURCE = VALID_PANEL_SOURCE.replace(
    '    "portfolio_num_i": 1,',
    '''    "portfolio_num_i": 1,
    "independence": {
        "signal_family": "five_day_momentum",
        "research_basis": "raw_market_data",
    },''',
).replace(
    "class Strategy(BaseStrategy):",
    '''def _build_signal_logic(close):
    score = close.pct_change(5).fillna(0.0)
    buy_signal = score.gt(0.03) & close.gt(close.rolling(20).mean())
    sell_signal = score.lt(-0.02) | close.lt(close.rolling(10).mean())
    candidate_priority = score.rank(pct=True)
    return buy_signal, sell_signal, candidate_priority


class Strategy(BaseStrategy):''',
)


def _codes(report: dict[str, object]) -> set[str]:
    return {
        str(issue["code"])
        for issue in report["issues"]
        if isinstance(issue, dict) and "code" in issue
    }


def test_static_check_accepts_current_single_contract() -> None:
    report = strategy_static_check.check_strategy_source(
        VALID_SINGLE_SOURCE,
        strict_authoring=True,
    )

    assert report["ok"] is True, report["issues"]
    assert "build_single_signals" in report["functions"]
    assert report["has_panel_features"] is False
    assert report["has_panel_signals"] is False


def test_static_check_accepts_explicit_panel_contract() -> None:
    report = strategy_static_check.check_strategy_source(VALID_PANEL_SOURCE)

    assert report["ok"] is True, report["issues"]
    assert report["has_panel_features"] is True
    assert report["has_panel_signals"] is True


def test_static_check_requires_both_panel_methods() -> None:
    source = VALID_PANEL_SOURCE.replace(
        '''    def compute_signals(self, panel):
        return SignalBatch(
            buy_raw=np.zeros(panel.row_count, dtype=bool),
            sell_raw=np.zeros(panel.row_count, dtype=bool),
            columns={"score": np.zeros(panel.row_count)},
        )
''',
        "",
    )

    report = strategy_static_check.check_strategy_source(source)

    assert report["ok"] is False
    assert "strategy_class_hook_missing" in _codes(report)


def test_static_check_accepts_dynamic_target_weight_without_signal_hook() -> None:
    report = strategy_static_check.check_strategy_source(VALID_DYNAMIC_TARGET_SOURCE)

    assert report["ok"] is True, report["issues"]
    assert report["has_panel_features"] is True
    assert report["has_panel_signals"] is False


def test_static_check_requires_custom_dynamic_target_hook() -> None:
    report = strategy_static_check.check_strategy_source(
        VALID_DYNAMIC_TARGET_SOURCE.replace(
            '''    def build_target_weights(self, context):
        return {"AAA.SZ": 0.3}
''',
            "",
        )
    )

    assert report["ok"] is False
    assert "strategy_class_hook_missing" in _codes(report)


@pytest.mark.parametrize("version", ["", "1.0"])
def test_static_check_rejects_missing_or_old_contract_version(version: str) -> None:
    source = VALID_PANEL_SOURCE.replace(
        '"strategy_contract_version": "2.0",',
        '' if not version else f'"strategy_contract_version": "{version}",',
    )

    report = strategy_static_check.check_strategy_source(source)

    assert "unsupported_strategy_contract" in _codes(report)


def test_static_check_rejects_global_config_and_removed_meta() -> None:
    source = VALID_SINGLE_SOURCE.replace(
        "from strategies.api import BaseStrategy, finalize_signals",
        "from config import get_config\nfrom strategies.api import BaseStrategy, finalize_signals",
    ).replace(
        '"execution_mode": "single",',
        '"execution_mode": "single",\n    "use_market_rank": True,',
    ).replace(
        'out = df.sort_values("trade_date", kind="mergesort").copy()',
        'get_config()\n        out = df.sort_values("trade_date", kind="mergesort").copy()',
    )

    report = strategy_static_check.check_strategy_source(source)

    assert {"forbidden_global_config", "removed_strategy_meta_key"} <= _codes(report)


@pytest.mark.parametrize(
    ("expression", "code"),
    [
        ('out["close"].shift(-1)', "future_data_shift"),
        ('out["close"].pct_change(-2)', "future_data_pct_change"),
        ('out["close"].rolling(5, center=True).mean()', "future_data_centered_rolling"),
    ],
)
def test_static_check_rejects_future_data(expression: str, code: str) -> None:
    source = VALID_SINGLE_SOURCE.replace(
        'out["score"] = out["close"].pct_change(5).fillna(0.0)',
        f'out["score"] = {expression}.fillna(0.0)',
    )

    report = strategy_static_check.check_strategy_source(source)

    assert code in _codes(report)


def test_static_check_rejects_strategy_owned_standard_signal_columns() -> None:
    source = VALID_SINGLE_SOURCE.replace(
        "return finalize_signals(out, buy_cond, sell_cond)",
        'out["buy_signal_raw"] = buy_cond\n        return out',
    )

    report = strategy_static_check.check_strategy_source(source)

    assert "direct_standard_signal_write" in _codes(report)


def test_independence_check_rejects_completed_strategy_imports() -> None:
    source = INDEPENDENT_PANEL_SOURCE.replace(
        "import numpy as np",
        (
            "import numpy as np\n"
            "from strategy_library.generated import completed_high_return_strategy"
        ),
    )

    report = strategy_static_check.check_strategy_source(
        source,
        enforce_independence=True,
    )

    assert report["ok"] is False
    assert "completed_strategy_source_reuse" in _codes(report)


def test_independence_check_rejects_parameter_only_strategy_variants(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text(INDEPENDENT_PANEL_SOURCE, encoding="utf-8")
    second.write_text(
        INDEPENDENT_PANEL_SOURCE.replace(
            '"signal_family": "five_day_momentum"',
            '"signal_family": "nine_day_momentum"',
        )
        .replace("pct_change(5)", "pct_change(9)")
        .replace("score.gt(0.03)", "score.gt(0.06)"),
        encoding="utf-8",
    )

    report = strategy_static_check.check_strategy_files(
        (first, second),
        enforce_independence=True,
    )

    assert report["ok"] is False
    assert {
        issue["code"] for issue in report["independence_issues"]
    } == {"strategy_cluster_variant"}


def test_independence_check_requires_raw_data_family_metadata() -> None:
    report = strategy_static_check.check_strategy_source(
        VALID_PANEL_SOURCE,
        enforce_independence=True,
    )

    assert report["ok"] is False
    assert "missing_independence_metadata" in _codes(report)


@pytest.mark.parametrize(
    "symbol",
    ["build_panel_features", "create_strategy_class", "StockSliceStrategy"],
)
def test_static_check_rejects_retired_panel_symbols(symbol: str) -> None:
    source = VALID_PANEL_SOURCE + f"\n{symbol} = None\n"

    report = strategy_static_check.check_strategy_source(source)

    assert "retired_panel_symbol" in _codes(report)


def test_static_check_rejects_required_constructor_arguments() -> None:
    source = VALID_PANEL_SOURCE.replace(
        "    def compute_features(self, panel):",
        "    def __init__(self, required):\n        self.required = required\n\n    def compute_features(self, panel):",
    )

    report = strategy_static_check.check_strategy_source(source)

    assert "strategy_constructor_requires_arguments" in _codes(report)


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
def test_official_templates_use_current_panel_methods(template_name: str) -> None:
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

    assert report["ok"] is True, report["issues"]
    assert {"compute_features", "compute_signals"} <= set(report["functions"])
