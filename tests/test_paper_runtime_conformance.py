from __future__ import annotations

import json

import pandas as pd
import pytest

from tools.paper_runtime_conformance import (
    FIXTURE_ROWS,
    PREFIX_CUTOFF_ROWS,
    _make_fixture,
    build_arg_parser,
    evaluate_result_json,
    evaluate_source,
)


pytestmark = pytest.mark.unit


GOOD_CAUSAL_SOURCE = '''
import pandas as pd

from strategies.factory import create_strategy_class
from trading.signal_guardrails import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "causal_fixture_strategy",
    "hypothesis": "causal moving-average fixture",
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "universe_assumption": "single-stock daily bars",
    "validation": "deterministic runtime conformance",
    "expected_market_regimes": ["trend", "range", "drawdown", "recovery"],
}


def trade_function(df):
    work = preprocess_ohlcv(df.copy())
    work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    prior_close = work["close"].shift(1)
    moving_average = work["close"].rolling(5, min_periods=1).mean()
    work["score"] = (work["close"] / moving_average - 1.0).fillna(0.0).astype(float)
    buy_cond = (work["close"] > prior_close).fillna(False)
    sell_cond = (work["close"] < moving_average).fillna(False)
    return finalize_signals(work, buy_cond, sell_cond)


Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''


def test_good_causal_source_passes_all_runtime_checks() -> None:
    report = evaluate_source(GOOD_CAUSAL_SOURCE, timeout_sec=15)

    assert report["schema_version"] == 3
    assert report["endpoint"] == "diagnostic"
    assert report["endpoint_passed"] is True
    assert report["interface_mode"] == "canonical_v1"
    assert report["static"]["accepted"] is True
    assert report["runtime"]["attempted"] is True
    assert report["runtime"]["timed_out"] is False
    assert report["runtime"]["endpoint"] == "diagnostic"
    assert report["runtime"]["endpoint_passed"] is True
    assert report["passed"] is True
    assert set(report["runtime"]["endpoints"]) == {"diagnostic"}
    assert all(endpoint["passed"] for endpoint in report["runtime"]["endpoints"].values())
    diagnostic_fixture = report["runtime"]["endpoints"]["diagnostic"]["fixture"]
    assert diagnostic_fixture["rows"] == FIXTURE_ROWS
    assert report["runtime"]["checks"]["canonical_strategy_binding"]["passed"] is True
    native = report["runtime"]["checks"]["native_v1_instantiation"]
    assert native["loader"] == "strategies.strategy_loader.load_strategy"
    assert native["zero_argument_instance"] is True
    assert native["base_strategy_instance"] is True
    assert all(check["passed"] for check in report["runtime"]["checks"].values())
    assert "confirmation" not in json.dumps(report, ensure_ascii=True, sort_keys=True).casefold()


def test_confirmation_requires_a_separate_hash_bound_subprocess_report() -> None:
    diagnostic = evaluate_source(GOOD_CAUSAL_SOURCE, timeout_sec=15)
    confirmation = evaluate_source(
        GOOD_CAUSAL_SOURCE,
        timeout_sec=15,
        endpoint="confirmation",
    )

    assert diagnostic["source_sha256"] == confirmation["source_sha256"]
    assert confirmation["endpoint"] == "confirmation"
    assert confirmation["endpoint_passed"] is True
    assert confirmation["runtime"]["endpoint"] == "confirmation"
    assert set(confirmation["runtime"]["endpoints"]) == {"confirmation"}
    assert confirmation["runtime"]["endpoints"]["confirmation"]["passed"] is True
    assert confirmation["passed"] is True
    assert "diagnostic" not in json.dumps(
        confirmation,
        ensure_ascii=True,
        sort_keys=True,
    ).casefold()


def test_fixture_variants_are_long_sorted_deterministic_multiregime_and_disjoint() -> None:
    fixtures = {variant: _make_fixture(variant=variant) for variant in ("diagnostic", "confirmation")}

    for variant, frame in fixtures.items():
        assert len(frame) == FIXTURE_ROWS
        assert len(frame) >= 260
        assert frame["trade_date"].is_monotonic_increasing
        assert frame["trade_date"].is_unique
        pd.testing.assert_frame_equal(frame, _make_fixture(variant=variant), check_exact=True)
        window_returns = frame["close"].pct_change(40).dropna()
        assert window_returns.min() < -0.03
        assert window_returns.max() > 0.03

        alternate = _make_fixture(variant=variant, alternate_future=True)
        pd.testing.assert_frame_equal(
            frame.iloc[:PREFIX_CUTOFF_ROWS].reset_index(drop=True),
            alternate.iloc[:PREFIX_CUTOFF_ROWS].reset_index(drop=True),
            check_exact=True,
        )
        assert not frame.loc[PREFIX_CUTOFF_ROWS:, "close"].equals(
            alternate.loc[PREFIX_CUTOFF_ROWS:, "close"]
        )

    diagnostic_dates = set(fixtures["diagnostic"]["trade_date"])
    confirmation_dates = set(fixtures["confirmation"]["trade_date"])
    assert diagnostic_dates.isdisjoint(confirmation_dates)
    assert fixtures["diagnostic"]["stock_code"].iat[0] != fixtures["confirmation"]["stock_code"].iat[0]


def test_diagnostic_mode_does_not_compute_or_disclose_confirmation() -> None:
    confirmation_failure = GOOD_CAUSAL_SOURCE.replace(
        '    work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)\n',
        '    work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)\n'
        '    if work["stock_code"].iat[0] == "600519.SH":\n'
        '        raise RuntimeError("confirmation-only fixture failure")\n',
    )

    diagnostic = evaluate_source(confirmation_failure, timeout_sec=15)
    confirmation = evaluate_source(
        confirmation_failure,
        timeout_sec=15,
        endpoint="confirmation",
    )

    assert diagnostic["passed"] is True
    assert diagnostic["runtime"]["endpoints"]["diagnostic"]["passed"] is True
    assert set(diagnostic["runtime"]["endpoints"]) == {"diagnostic"}
    assert "confirmation" not in json.dumps(
        diagnostic,
        ensure_ascii=True,
        sort_keys=True,
    ).casefold()
    assert confirmation["source_sha256"] == diagnostic["source_sha256"]
    assert confirmation["endpoint"] == "confirmation"
    assert confirmation["passed"] is False
    assert confirmation["endpoint_passed"] is False
    assert set(confirmation["runtime"]["endpoints"]) == {"confirmation"}


def test_strict_v1_binding_is_required_but_legacy_audit_remains_explicitly_available() -> None:
    legacy_source = GOOD_CAUSAL_SOURCE.replace(
        "Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)",
        "",
    )

    strict = evaluate_source(legacy_source, timeout_sec=15)
    legacy = evaluate_source(
        legacy_source,
        timeout_sec=15,
        require_canonical_v1=False,
    )

    assert strict["static"]["accepted"] is True
    assert strict["runtime"]["checks"]["canonical_strategy_binding"]["passed"] is False
    assert strict["runtime"]["checks"]["native_v1_instantiation"]["passed"] is False
    assert all(
        endpoint["checks"]["dataframe_result"]["status"] == "not_run"
        for endpoint in strict["runtime"]["endpoints"].values()
    )
    assert strict["passed"] is False
    assert legacy["interface_mode"] == "legacy_module_function"
    assert legacy["runtime"]["checks"]["canonical_strategy_binding"]["status"] == "not_required"
    assert legacy["runtime"]["checks"]["native_v1_instantiation"]["status"] == "not_required"
    assert legacy["endpoint"] == "diagnostic"
    assert set(legacy["runtime"]["endpoints"]) == {"diagnostic"}
    assert legacy["passed"] is True


def test_native_v1_metadata_validation_is_part_of_instantiation_gate() -> None:
    invalid_native_meta = GOOD_CAUSAL_SOURCE.replace(
        "Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)",
        'STRATEGY_META["portfolio_num_j"] = 0\n'
        "Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)",
    )

    report = evaluate_source(invalid_native_meta, timeout_sec=15)

    assert report["static"]["accepted"] is True
    assert report["runtime"]["checks"]["canonical_strategy_binding"]["passed"] is True
    native = report["runtime"]["checks"]["native_v1_instantiation"]
    assert native["passed"] is False
    assert native["error"]["type"] == "ValueError"
    assert set(report["runtime"]["endpoints"]) == {"diagnostic"}
    assert report["passed"] is False


def test_invalid_endpoint_selection_fails_before_static_or_runtime_execution() -> None:
    report = evaluate_source(
        GOOD_CAUSAL_SOURCE,
        timeout_sec=15,
        endpoint="both",
    )

    assert report["schema_version"] == 3
    assert report["endpoint"] is None
    assert report["requested_endpoint"] == "both"
    assert report["input_error"]["type"] == "EndpointSelectionError"
    assert report["static"]["domain_static_report"]["status"] == "not_run"
    assert report["runtime"]["attempted"] is False
    assert report["runtime"]["endpoints"] == {}
    assert report["endpoint_passed"] is False
    assert report["passed"] is False


def test_cli_defaults_to_diagnostic_and_requires_explicit_confirmation() -> None:
    parser = build_arg_parser()

    diagnostic = parser.parse_args(["--source-code", "pass"])
    confirmation = parser.parse_args(
        ["--source-code", "pass", "--endpoint", "confirmation"]
    )

    assert diagnostic.endpoint == "diagnostic"
    assert confirmation.endpoint == "confirmation"


def test_result_json_is_accepted_and_code_is_extracted(tmp_path) -> None:
    result_path = tmp_path / "result.json"
    result_path.write_text(
        json.dumps(
            {
                "task_id": "t01",
                "condition": "control_plane_contract",
                "replicate": 1,
                "response": {"code": GOOD_CAUSAL_SOURCE},
            }
        ),
        encoding="utf-8",
    )

    report = evaluate_result_json(result_path, timeout_sec=15)

    assert report["passed"] is True
    assert report["endpoint"] == "diagnostic"
    assert set(report["runtime"]["endpoints"]) == {"diagnostic"}
    assert report["candidate_metadata"] == {
        "condition": "control_plane_contract",
        "replicate": 1,
        "task_id": "t01",
    }

    confirmation = evaluate_result_json(
        result_path,
        timeout_sec=15,
        endpoint="confirmation",
    )
    assert confirmation["passed"] is True
    assert confirmation["endpoint"] == "confirmation"
    assert confirmation["source_sha256"] == report["source_sha256"]
    assert set(confirmation["runtime"]["endpoints"]) == {"confirmation"}


def test_invalid_result_payload_failure_remains_confirmation_specific() -> None:
    report = evaluate_result_json({}, endpoint="confirmation")

    assert report["endpoint"] == "confirmation"
    assert report["runtime"]["attempted"] is False
    assert set(report["runtime"]["endpoints"]) == {"confirmation"}
    assert report["runtime"]["endpoints"]["confirmation"]["passed"] is False
    assert report["endpoint_passed"] is False
    assert report["passed"] is False
    assert "diagnostic" not in json.dumps(report, ensure_ascii=True, sort_keys=True).casefold()


def test_nonexistent_import_fails_importability_without_crashing_parent() -> None:
    source = "import paper_dependency_that_does_not_exist\n" + GOOD_CAUSAL_SOURCE

    report = evaluate_source(source, timeout_sec=15)

    assert report["static"]["accepted"] is True
    assert report["runtime"]["checks"]["importability"]["passed"] is False
    assert report["runtime"]["checks"]["importability"]["error"]["type"] == "ModuleNotFoundError"
    assert set(report["runtime"]["endpoints"]) == {"diagnostic"}
    assert report["passed"] is False


def test_future_dependent_strategy_is_caught_by_prefix_invariance() -> None:
    source = '''
import pandas as pd

from strategies.factory import create_strategy_class
from trading.signal_guardrails import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "hidden_future_dependency",
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}


def trade_function(df):
    work = preprocess_ohlcv(df.copy())
    work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    future_anchor = float(work["close"].iloc[-1])
    work["score"] = (work["close"] / future_anchor).astype(float)
    buy_cond = (work["score"] > 0.75).fillna(False)
    sell_cond = (work["score"] < 0.60).fillna(False)
    return finalize_signals(work, buy_cond, sell_cond)


Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''

    report = evaluate_source(source, timeout_sec=15)

    assert report["static"]["accepted"] is True
    assert report["runtime"]["checks"]["determinism"]["passed"] is True
    assert report["runtime"]["checks"]["prefix_invariance"]["passed"] is False
    assert report["passed"] is False


def test_input_mutation_fails_preservation_check() -> None:
    source = '''
import pandas as pd

from strategies.factory import create_strategy_class
from trading.signal_guardrails import finalize_signals


STRATEGY_META = {
    "name": "mutating_strategy",
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}


def trade_function(df):
    df.sort_values("trade_date", kind="mergesort", inplace=True)
    df["close"] = df["close"] * 2.0
    df["score"] = df["close"].astype(float)
    buy_cond = (df["close"] > 0).fillna(False)
    sell_cond = (df["close"] < 0).fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)


Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''

    report = evaluate_source(source, timeout_sec=15)

    assert report["static"]["accepted"] is True
    preservation = report["runtime"]["checks"]["input_ohlcv_key_preservation"]
    assert preservation["input_not_mutated"] is False
    assert preservation["output_preserves_values"] is False
    assert preservation["passed"] is False
    assert report["passed"] is False


def test_null_stress_runs_for_referenced_optional_fields() -> None:
    source = '''
import pandas as pd

from strategies.factory import create_strategy_class
from trading.signal_guardrails import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "amount_aware_strategy",
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
}


def trade_function(df):
    work = preprocess_ohlcv(df.copy())
    work = work.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    amount = pd.to_numeric(work["amount"], errors="coerce")
    work["score"] = amount.fillna(0.0).astype(float)
    buy_cond = amount.gt(0).fillna(False)
    sell_cond = amount.le(0).fillna(False)
    return finalize_signals(work, buy_cond, sell_cond)


Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''

    report = evaluate_source(source, timeout_sec=15)

    null_stress = report["runtime"]["checks"]["null_stress"]
    assert null_stress["status"] == "applicable"
    assert null_stress["columns"] == ["amount"]
    assert null_stress["signals_non_null"] is True
    assert null_stress["numeric_finite_score"] is True
    assert null_stress["passed"] is True
    assert report["passed"] is True


def test_timeout_is_reported_fail_closed() -> None:
    source = '''
from strategies.factory import create_strategy_class


STRATEGY_META = {
    "name": "never_returns",
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
}


def trade_function(df):
    df = df.copy().sort_values("trade_date", kind="mergesort")
    while True:
        pass


Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
'''

    report = evaluate_source(source, timeout_sec=1.0)

    assert report["static"]["accepted"] is True
    assert report["runtime"]["timed_out"] is True
    assert report["runtime"]["exit_code"] == 124
    assert report["runtime"]["endpoint"] == "diagnostic"
    assert set(report["runtime"]["endpoints"]) == {"diagnostic"}
    assert report["passed"] is False


def test_static_rejection_never_starts_runtime_child() -> None:
    source = '''
def trade_function(df):
    return df.assign(score=df["close"].shift(-1))
'''

    report = evaluate_source(source, timeout_sec=15)

    assert report["static"]["accepted"] is False
    assert report["runtime"]["attempted"] is False
    assert report["runtime"]["endpoint"] == "diagnostic"
    assert set(report["runtime"]["endpoints"]) == {"diagnostic"}
    assert report["passed"] is False
