from __future__ import annotations

from types import SimpleNamespace

import pytest

from core.exceptions import ConfigurationError
from strategies.api import validate_strategy_module
from strategies.spec import get_strategy_spec, validate_strategy_contract


pytestmark = pytest.mark.unit


def _base_meta(**overrides):
    meta = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }
    meta.update(overrides)
    return meta


def test_strategy_spec_parses_optional_research_contract_fields() -> None:
    strategy = SimpleNamespace(
        STRATEGY_META=_base_meta(
            name="momentum_rotation",
            hypothesis="20 day momentum has short-term continuation.",
            required_fields=["trade_date", "stock_code", "close", "volume"],
            universe_assumption={
                "source": "runtime",
                "filters": {"exclude_st": True, "exclude_bj": True},
            },
            validation={
                "train_period": ["2020-01-01", "2023-12-31"],
                "test_period": ["2024-01-01", "2025-12-31"],
            },
            expected_market_regime="trend,risk_on",
        )
    )

    spec = get_strategy_spec(module=strategy)
    payload = spec.to_dict()

    assert spec.name == "momentum_rotation"
    assert spec.hypothesis == "20 day momentum has short-term continuation."
    assert spec.required_fields == ("trade_date", "stock_code", "close", "volume")
    assert spec.universe_assumption["filters"]["exclude_st"] is True
    assert spec.validation["test_period"] == ["2024-01-01", "2025-12-31"]
    assert spec.expected_market_regimes == ("trend", "risk_on")
    assert payload["name"] == "momentum_rotation"
    assert payload["required_fields"] == ["trade_date", "stock_code", "close", "volume"]

    report = validate_strategy_contract(spec, strict=True)

    assert report["ok"] is True
    assert report["status"] == "pass"
    assert report["issues"] == []


def test_strategy_contract_keeps_legacy_minimal_meta_warning_only() -> None:
    spec = get_strategy_spec(module=SimpleNamespace(STRATEGY_META=_base_meta()))

    report = validate_strategy_contract(spec)
    strict_report = validate_strategy_contract(spec, strict=True)
    codes = {issue["code"] for issue in report["issues"]}

    assert report["ok"] is True
    assert report["status"] == "warn"
    assert strict_report["ok"] is False
    assert strict_report["status"] == "fail"
    assert "missing_hypothesis" in codes
    assert "missing_universe_assumption" in codes
    assert "missing_validation_plan" in codes


def test_strategy_spec_rejects_non_object_universe_assumption() -> None:
    strategy = SimpleNamespace(STRATEGY_META=_base_meta(universe_assumption=["all_a_share"]))

    with pytest.raises(ConfigurationError, match="universe_assumption 类型不支持"):
        get_strategy_spec(module=strategy)


def test_strategy_spec_rejects_invalid_validation_period_shape() -> None:
    strategy = SimpleNamespace(
        STRATEGY_META=_base_meta(
            name="bad_validation",
            hypothesis="demo",
            required_fields=["close"],
            universe_assumption={"source": "runtime"},
            validation={"train_period": ["2020-01-01"], "test_period": ["2024-01-01", "2025-01-01"]},
            expected_market_regimes=["trend"],
        )
    )

    spec = get_strategy_spec(module=strategy)
    report = validate_strategy_contract(spec)

    assert report["ok"] is False
    assert report["status"] == "fail"
    assert any(issue["code"] == "invalid_train_period" for issue in report["issues"])


def test_validate_strategy_module_passes_full_contract(tmp_path, monkeypatch) -> None:
    strategy_path = tmp_path / "contract_strategy.py"
    strategy_path.write_text(
        """
from strategies.api import BaseStrategy, finalize_signals

STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "single",
        "name": "contract_strategy",
        "hypothesis": "Score ranks stable short-term continuation.",
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "required_fields": ["trade_date", "stock_code", "close", "open"],
        "universe_assumption": {"source": "runtime", "filters": {"exclude_st": True}},
        "validation": {
            "train_period": ["2020-01-01", "2023-12-31"],
            "test_period": ["2024-01-01", "2025-12-31"],
        },
        "expected_market_regimes": ["trend"],
}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def build_single_signals(self, df):
        df = df.sort_values("trade_date").copy()
        df["score"] = df["close"].pct_change(20).fillna(0.0)
        buy_cond = df["score"] > 0
        sell_cond = df["score"] < 0
        buy_cond = buy_cond.fillna(False)
        sell_cond = sell_cond.fillna(False)
        return finalize_signals(df, buy_cond, sell_cond)
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")

    payload = validate_strategy_module(str(strategy_path), strict=True)

    assert payload["ok"] is True
    assert payload["status"] == "pass"
    assert payload["strategy_spec"]["name"] == "contract_strategy"
    assert payload["summary"] == {"error": 0, "warning": 0}


def test_validate_strategy_module_strict_fails_minimal_contract(tmp_path, monkeypatch) -> None:
    strategy_path = tmp_path / "legacy_strategy.py"
    strategy_path.write_text(
        """
from strategies.api import BaseStrategy, finalize_signals

STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "single",
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def build_single_signals(self, df):
        df = df.sort_values("trade_date").copy()
        df["score"] = 1.0
        buy_cond = (df["score"] > 0).fillna(False)
        sell_cond = (df["score"] < 0).fillna(False)
        return finalize_signals(df, buy_cond, sell_cond)
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")

    payload = validate_strategy_module(
        str(strategy_path),
        strict=True,
        include_static=False,
    )
    codes = {issue["code"] for issue in payload["issues"]}

    assert payload["ok"] is False
    assert payload["status"] == "fail"
    assert "missing_hypothesis" in codes
