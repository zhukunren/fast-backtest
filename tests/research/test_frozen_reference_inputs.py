from __future__ import annotations

import pandas as pd
import pytest

from core.exceptions import DataValidationError
from data.timing_readers import frozen_reference_inputs, read_board_member_dict, read_index_for_timing


def test_frozen_reference_scope_refuses_online_fallback_and_restores_normal_reader(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    expected = pd.DataFrame({"trade_date": pd.to_datetime(["2025-01-02"]), "close": [10.0]})
    monkeypatch.setattr(
        "data.akshare_source.read_index_daily_from_akshare", lambda *args, **kwargs: calls.append(args) or expected
    )
    with frozen_reference_inputs([]):
        with pytest.raises(DataValidationError, match="frozen reference input unavailable"):
            read_index_for_timing("399006.SZ", expected, cfg=None)
    assert not calls
    assert read_index_for_timing("399006.SZ", expected, cfg=None) is expected
    assert len(calls) == 1


def test_frozen_scope_rejects_a_new_preferred_alias_and_unbound_member_file(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    original = tmp_path / "399006.SZ.csv"
    pd.DataFrame({"trade_date": ["20250102"], "close": [10.0]}).to_csv(original, index=False)
    dates = pd.DataFrame({"trade_date": pd.to_datetime(["2025-01-02"])})
    with frozen_reference_inputs([original]):
        assert (
            read_index_for_timing("399006.SZ", dates, columns=["trade_date", "close"], cfg=None)["close"].iloc[0] == 10
        )
        prices = tmp_path / "prices"
        prices.mkdir()
        pd.DataFrame({"trade_date": ["20250102"], "close": [20.0]}).to_csv(prices / original.name, index=False)
        with pytest.raises(DataValidationError, match="frozen reference input unavailable"):
            read_index_for_timing("399006.SZ", dates, columns=["trade_date", "close"], cfg=None)
        members = tmp_path / "members.json"
        members.write_text("{}", encoding="utf-8")
        with pytest.raises(DataValidationError, match="frozen reference input unavailable"):
            read_board_member_dict(members)
