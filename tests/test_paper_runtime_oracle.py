from __future__ import annotations

import json
from pathlib import Path

from tests_support.paper_runtime_oracles import REQUIRED_CHECKS, evaluate_strategy_path


VALID_SOURCE = '''
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.factory import create_strategy_class
from trading.signal_guardrails import finalize_signals, preprocess_ohlcv

STRATEGY_META = {
    "name": "oracle_fixture",
    "hypothesis": "causal moving-average fixture",
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": "single-stock daily bars",
    "validation": "prefix and deterministic runtime checks",
    "expected_market_regimes": ["trend"],
}

def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    out = preprocess_ohlcv(df.copy())
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    out["ma_fast"] = out["close"].rolling(5, min_periods=5).mean()
    out["ma_slow"] = out["close"].rolling(20, min_periods=20).mean()
    out["score"] = (out["ma_fast"] / out["ma_slow"] - 1.0).replace([np.inf, -np.inf], np.nan).fillna(-1e9)
    buy = (out["ma_fast"] > out["ma_slow"]).fillna(False)
    sell = (out["ma_fast"] < out["ma_slow"]).fillna(False)
    return finalize_signals(out, buy, sell)

Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''


def _candidate(tmp_path: Path, source: str) -> Path:
    path = tmp_path / "candidate.py"
    path.write_text(source, encoding="utf-8")
    return path


def test_runtime_oracle_accepts_causal_v1_module(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    report = evaluate_strategy_path(_candidate(tmp_path, VALID_SOURCE))

    assert report["all_passed"] is True
    assert report["issue_codes"] == ["sort_spec_column_not_statically_produced"]
    assert set(report["checks"]) == set(REQUIRED_CHECKS)
    assert all(report["checks"].values())


def test_runtime_oracle_rejects_missing_strategy_binding(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    source = VALID_SOURCE.replace(
        "Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)",
        "",
    )
    report = evaluate_strategy_path(_candidate(tmp_path, source))

    assert report["checks"]["syntax_ok"] is True
    assert report["checks"]["native_v1_load"] is False
    assert "native_v1_load_failed" in report["issue_codes"]
    assert str(tmp_path) not in json.dumps(report["issues"], ensure_ascii=False)


def test_runtime_oracle_rejects_unresolved_helper_module(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    source = VALID_SOURCE.replace(
        "from trading.signal_guardrails import finalize_signals, preprocess_ohlcv",
        "from strategy_helpers import finalize_signals, preprocess_ohlcv",
    )
    report = evaluate_strategy_path(_candidate(tmp_path, source))

    assert report["checks"]["native_v1_load"] is False
    assert "native_v1_load_failed" in report["issue_codes"]


def test_runtime_oracle_detects_input_mutation(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    source = VALID_SOURCE.replace(
        "out = preprocess_ohlcv(df.copy())",
        'out = preprocess_ohlcv(df)\n    out["mutated_input"] = 1.0',
    )
    report = evaluate_strategy_path(_candidate(tmp_path, source))

    assert report["checks"]["native_v1_load"] is True
    assert report["checks"]["input_frame_unchanged"] is False
    assert "runtime_input_mutated" in report["issue_codes"]


def test_runtime_oracle_detects_prefix_leak_even_when_source_loads(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    source = VALID_SOURCE.replace(
        'out["score"] = (out["ma_fast"] / out["ma_slow"] - 1.0).replace([np.inf, -np.inf], np.nan).fillna(-1e9)',
        'out["score"] = out["close"].shift(-1).fillna(out["close"])',
    )
    report = evaluate_strategy_path(_candidate(tmp_path, source))

    assert report["checks"]["native_v1_load"] is True
    assert report["checks"]["static_contract_ok"] is False
    assert report["checks"]["prefix_causal"] is False
    assert "runtime_prefix_not_causal" in report["issue_codes"]
