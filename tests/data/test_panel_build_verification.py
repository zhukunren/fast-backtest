from __future__ import annotations

import pandas as pd
import pytest

import tools._support.data.panel_build_outputs as outputs
from core.exceptions import DataSourceError, DataValidationError
from data.incomplete_ohlcv import IncompleteOhlcvDataError
from tools._support.data.panel_build_stats import StatsAccumulator

pytestmark = pytest.mark.unit


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "stock_code": ["600000.SH", " 000001.sz ", "000001.SZ", "600000.SH", "000001.SZ", "000001.SZ"],
            "trade_date": ["20240103", "20240102", "20240102", "20240103", "20240103", "20240102"],
            "open": [10.0] * 6,
            "high": [11.0] * 6,
            "low": [9.0] * 6,
            "close": [10.5] * 6,
            "volume": [100.0] * 6,
        }
    )


def _whole_frame_stats(frame):
    normalized = outputs.normalize_panel_frame(frame)
    acc = StatsAccumulator(list(frame.columns), audit_source="tools.build_panel_parquet.verify")
    acc.add_incomplete_ohlcv(normalized)
    acc.add(normalized)
    return acc.snapshot()


@pytest.mark.parametrize("batch_rows", [1, 2, 4])
def test_verification_streams_batches_with_exact_cross_batch_duplicates(monkeypatch, tmp_path, batch_rows) -> None:
    frame = _frame()
    expected = _whole_frame_stats(frame)
    assert expected.duplicate_keys == 3
    path = tmp_path / "panel.parquet"
    frame.to_parquet(path, row_group_size=3, index=False)
    original = outputs.normalize_panel_frame
    batch_sizes = []

    def normalize(batch, **kwargs):
        batch_sizes.append(len(batch))
        assert len(batch) <= batch_rows
        return original(batch, **kwargs)

    def reject_full_read(*args, **kwargs):
        pytest.fail("verification must not read the complete panel into pandas")

    monkeypatch.setattr(outputs, "VERIFY_BATCH_ROWS", batch_rows)
    monkeypatch.setattr(outputs, "normalize_panel_frame", normalize)
    monkeypatch.setattr(pd, "read_parquet", reject_full_read)

    assert outputs.verify_panel_parquet(path) == expected
    assert outputs.stats(frame) == expected
    assert len(batch_sizes) >= 4


@pytest.mark.parametrize("policy", ["drop_warn", "reject"])
def test_verification_keeps_ohlcv_policy_across_wholly_invalid_batches(monkeypatch, tmp_path, policy) -> None:
    frame = _frame()
    frame.loc[[0, 1, 4, 5], "open"] = float("nan")
    expected = _whole_frame_stats(frame)
    path = tmp_path / "panel.parquet"
    frame.to_parquet(path, index=False)
    monkeypatch.setattr(outputs, "VERIFY_BATCH_ROWS", 2)
    warnings = []
    monkeypatch.setattr(outputs, "log_warn", warnings.append)

    if policy == "reject":
        with pytest.raises(IncompleteOhlcvDataError):
            outputs.verify_panel_parquet(path, incomplete_ohlcv_policy=policy)
    else:
        assert outputs.verify_panel_parquet(path, incomplete_ohlcv_policy=policy) == expected
        assert len(warnings) == 1
        assert '"dropped_rows":4' in warnings[0]


def test_verification_rejects_a_panel_with_no_valid_ohlcv_rows(monkeypatch, tmp_path) -> None:
    frame = _frame()
    frame["close"] = float("nan")
    path = tmp_path / "panel.parquet"
    frame.to_parquet(path, index=False)
    monkeypatch.setattr(outputs, "VERIFY_BATCH_ROWS", 2)

    with pytest.raises(IncompleteOhlcvDataError) as caught:
        outputs.verify_panel_parquet(path)
    assert caught.value.diagnostic.input_rows == 6
    assert caught.value.diagnostic.all_rows_invalid


@pytest.mark.parametrize("invalid", ["missing_key", "nat"])
def test_verification_rejects_invalid_keys(monkeypatch, tmp_path, invalid) -> None:
    frame = _frame()
    if invalid == "missing_key":
        frame = frame.drop(columns="stock_code")
    else:
        frame["trade_date"] = pd.to_datetime(frame["trade_date"])
        frame.loc[3, "trade_date"] = pd.NaT
    path = tmp_path / "panel.parquet"
    frame.to_parquet(path, index=False)
    monkeypatch.setattr(outputs, "VERIFY_BATCH_ROWS", 2)

    with pytest.raises(DataValidationError):
        outputs.verify_panel_parquet(path)


def test_verification_preserves_empty_panel_columns_and_wraps_read_errors(tmp_path) -> None:
    frame = _frame().iloc[:0]
    path = tmp_path / "panel.parquet"
    frame.to_parquet(path, index=True)
    assert outputs.verify_panel_parquet(path) == outputs.stats(frame)
    path.write_bytes(b"not a parquet file")
    with pytest.raises(DataSourceError, match="Parquet panel"):
        outputs.verify_panel_parquet(path)
