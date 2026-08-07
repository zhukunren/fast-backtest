from __future__ import annotations

import pandas as pd
import pytest

from data.incomplete_ohlcv import (
    INCOMPLETE_OHLCV_DIAGNOSTIC_ATTR,
    IncompleteOhlcvAuditAccumulator,
    IncompleteOhlcvDataError,
    IncompleteOhlcvDiagnostic,
    apply_incomplete_ohlcv_policy,
    configured_incomplete_ohlcv_policy,
)
from data.market_data_frames import _finalize_ohlcv_frame


pytestmark = pytest.mark.unit


def _mixed_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": ["2024-01-03", "2024-01-01", "2024-01-02"],
            "stock_code": ["CCC.SZ", "AAA.SZ", "BBB.SZ"],
            "open": ["bad", 10.0, 20.0],
            "high": [30.5, 10.5, 20.5],
            "low": [29.5, 9.5, 19.5],
            "close": [30.0, 10.0, None],
            "volume": [300.0, 100.0, 200.0],
        }
    )


def test_drop_warn_filters_mixed_rows_and_emits_structured_diagnostic(capsys) -> None:
    cleaned, diagnostic = apply_incomplete_ohlcv_policy(
        _mixed_frame(),
        policy="drop_warn",
        source="unit-test",
    )

    assert cleaned["stock_code"].tolist() == ["AAA.SZ"]
    assert diagnostic.to_dict() == cleaned.attrs[INCOMPLETE_OHLCV_DIAGNOSTIC_ATTR]
    assert diagnostic.input_rows == 3
    assert diagnostic.kept_rows == 1
    assert diagnostic.dropped_rows == 2
    assert diagnostic.required_columns == ("open", "high", "low", "close", "volume")
    assert diagnostic.error_samples == (
        {"stock_code": "BBB.SZ", "trade_date": "2024-01-02", "invalid_columns": ["close"]},
        {"stock_code": "CCC.SZ", "trade_date": "2024-01-03", "invalid_columns": ["open"]},
    )
    output = capsys.readouterr().out
    assert "[OHLCV_INCOMPLETE]" in output
    assert '"dropped_rows":2' in output


def test_diagnostic_samples_are_deterministic_after_input_reordering() -> None:
    _, first = apply_incomplete_ohlcv_policy(
        _mixed_frame(), policy="drop_warn", source="unit-test", emit_warning=False
    )
    _, second = apply_incomplete_ohlcv_policy(
        _mixed_frame().iloc[::-1], policy="drop_warn", source="unit-test", emit_warning=False
    )

    assert first.error_samples == second.error_samples


def test_reject_fails_on_any_incomplete_row_with_structured_diagnostic() -> None:
    with pytest.raises(IncompleteOhlcvDataError) as excinfo:
        apply_incomplete_ohlcv_policy(
            _mixed_frame(),
            policy="reject",
            source="unit-test",
        )

    diagnostic = excinfo.value.diagnostic
    assert diagnostic.outcome == "rejected"
    assert diagnostic.input_rows == 3
    assert diagnostic.kept_rows == 1
    assert diagnostic.dropped_rows == 2
    assert "incomplete OHLCV rows rejected" in str(excinfo.value)


@pytest.mark.parametrize("policy", ["drop_warn", "reject"])
def test_all_invalid_rows_fail_explicitly_and_consistently(policy: str) -> None:
    all_invalid = _mixed_frame().iloc[[0, 2]].copy()

    with pytest.raises(IncompleteOhlcvDataError) as excinfo:
        apply_incomplete_ohlcv_policy(all_invalid, policy=policy, source="unit-test")

    diagnostic = excinfo.value.diagnostic
    assert diagnostic.outcome == "all_invalid"
    assert diagnostic.all_rows_invalid is True
    assert diagnostic.input_rows == diagnostic.dropped_rows == 2
    assert diagnostic.kept_rows == 0


def test_market_data_finalizer_uses_the_central_policy_and_preserves_diagnostic() -> None:
    base_columns = ["trade_date", "stock_code", "open", "high", "low", "close", "volume"]

    cleaned = _finalize_ohlcv_frame(_mixed_frame(), base_columns)

    assert cleaned["stock_code"].tolist() == ["AAA.SZ"]
    assert cleaned.attrs[INCOMPLETE_OHLCV_DIAGNOSTIC_ATTR]["dropped_rows"] == 2
    with pytest.raises(IncompleteOhlcvDataError):
        _finalize_ohlcv_frame(
            _mixed_frame(),
            base_columns,
            incomplete_ohlcv_policy="reject",
        )


def test_policy_rejects_unknown_mode_and_invalid_sample_limit() -> None:
    with pytest.raises(ValueError, match="must be one of"):
        apply_incomplete_ohlcv_policy(_mixed_frame(), policy="silent_drop", source="unit-test")
    with pytest.raises(ValueError, match="positive integer"):
        apply_incomplete_ohlcv_policy(
            _mixed_frame(), policy="drop_warn", source="unit-test", sample_limit=0
        )
    with pytest.raises(ValueError, match="positive integer"):
        apply_incomplete_ohlcv_policy(
            _mixed_frame(), policy="drop_warn", source="unit-test", sample_limit=True
        )
    with pytest.raises(TypeError, match="pandas.DataFrame"):
        apply_incomplete_ohlcv_policy(object(), source="unit-test")


def test_clean_and_columnless_inputs_keep_all_rows_without_warning(capsys) -> None:
    clean = _mixed_frame().iloc[[1]].copy()
    cleaned, diagnostic = apply_incomplete_ohlcv_policy(clean, source="unit-test")
    pd.testing.assert_frame_equal(
        cleaned.reset_index(drop=True),
        clean.reset_index(drop=True),
        check_dtype=False,
    )
    assert diagnostic.outcome == "clean"
    assert diagnostic.all_rows_invalid is False
    assert capsys.readouterr().out == ""

    no_ohlcv = clean.loc[:, ["trade_date", "stock_code"]]
    unchanged, columnless_diagnostic = apply_incomplete_ohlcv_policy(
        no_ohlcv,
        source="unit-test",
    )
    assert unchanged.equals(no_ohlcv)
    assert columnless_diagnostic.required_columns == ()


def test_configured_policy_defaults_and_reads_panel_setting() -> None:
    assert configured_incomplete_ohlcv_policy(None) == "drop_warn"
    cfg = type("Config", (), {"panel": type("Panel", (), {"incomplete_ohlcv_policy": "REJECT"})()})()
    assert configured_incomplete_ohlcv_policy(cfg) == "reject"


def test_diagnostic_round_trip_and_accumulator_are_deterministic() -> None:
    _, first = apply_incomplete_ohlcv_policy(
        _mixed_frame(),
        source="first",
        emit_warning=False,
    )
    assert IncompleteOhlcvDiagnostic.from_value(first) is first
    restored = IncompleteOhlcvDiagnostic.from_value(first.to_dict())
    assert restored.to_dict() == first.to_dict()

    accumulator = IncompleteOhlcvAuditAccumulator("drop_warn", "aggregate", sample_limit=1)
    accumulator.add(first)
    accumulator.add(
        {
            "policy": "drop_warn",
            "source": "second",
            "outcome": "clean",
            "input_rows": 1,
            "kept_rows": 1,
            "dropped_rows": 0,
            "required_columns": ["volume", "open"],
            "error_samples": ["ignored"],
        }
    )
    snapshot = accumulator.snapshot()
    assert snapshot.input_rows == 4
    assert snapshot.kept_rows == 2
    assert snapshot.dropped_rows == 2
    assert snapshot.required_columns == ("open", "high", "low", "close", "volume")
    assert len(snapshot.error_samples) == 1

    with pytest.raises(ValueError, match="different policies"):
        accumulator.add(
            IncompleteOhlcvDiagnostic(
                policy="reject",
                source="bad",
                outcome="clean",
                input_rows=0,
                kept_rows=0,
                dropped_rows=0,
                required_columns=(),
            )
        )
