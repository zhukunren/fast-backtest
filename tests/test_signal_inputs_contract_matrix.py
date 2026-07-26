from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.signal import inputs
from core.exceptions import DataValidationError
from core.schema import SIGNAL_NORMALIZED_ATTR


pytestmark = pytest.mark.unit


def _signal_frame(code: str = "AAA.SZ") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": ["20240102"],
            "stock_code": [code],
            "direction": ["buy"],
        }
    )


def test_get_trade_days_requires_cfg_uses_exchange_and_rejects_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(DataValidationError, match="显式传入 cfg"):
        inputs.get_trade_days("20240101", "20240102")
    cfg = SimpleNamespace(tushare=SimpleNamespace(exchange="SSE"))
    captured: list[tuple[str, object]] = []

    def _days(_start, _end, *, exchange, cfg, calendar_cache):
        captured.append((exchange, calendar_cache))
        return [pd.Timestamp("2024-01-02")]

    monkeypatch.setattr(inputs, "get_trade_days_cached", _days)
    marker = object()
    assert inputs.get_trade_days(
        "20240101", "20240102", cfg=cfg, calendar_cache=marker
    ) == [pd.Timestamp("2024-01-02")]
    assert captured == [("SSE", marker)]
    assert inputs.get_trade_days("20240101", "20240102", exchange="SZSE", cfg=cfg)
    assert captured[-1][0] == "SZSE"
    monkeypatch.setattr(inputs, "get_trade_days_cached", lambda *_args, **_kwargs: [])
    with pytest.raises(DataValidationError, match="trade_cal 为空"):
        inputs.get_trade_days("20240101", "20240102", cfg=cfg)


def test_signal_file_reader_sorts_filters_and_classifies_all_input_kinds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = [
        "~$temp.xlsx",
        "merged_signals.csv",
        "all_trade_dates.csv",
        "notes.csv",
        "image.png",
        "BBB_signal.csv",
        "AAA_signal.csv",
        "EMPTY_signal.csv",
        "BAD_signal.csv",
        "READ_signal.csv",
        "CCC_signal.xlsx",
    ]
    for name in names:
        (tmp_path / name).write_text("placeholder", encoding="utf-8")

    def _read_csv(path: str, **_kwargs):
        name = Path(path).name
        if name == "READ_signal.csv":
            raise OSError("cannot read")
        if name == "EMPTY_signal.csv":
            return pd.DataFrame()
        if name == "BAD_signal.csv":
            return pd.DataFrame({"bad": [1]})
        return _signal_frame(name.removesuffix("_signal.csv"))

    monkeypatch.setattr(pd, "read_csv", _read_csv)
    monkeypatch.setattr(pd, "read_excel", lambda path: _signal_frame(Path(path).stem.removesuffix("_signal")))
    combined, report = inputs.read_and_concat_signal_files(tmp_path)

    assert combined["stock_code"].tolist() == ["AAA", "BBB", "CCC"]
    statuses = report.set_index("filename").to_dict(orient="index")
    assert statuses["~$temp.xlsx"]["reason"] == "excel_temp_file"
    assert statuses["merged_signals.csv"]["reason"] == "generated_output"
    assert statuses["all_trade_dates.csv"]["reason"] == "generated_output"
    assert statuses["notes.csv"]["reason"] == "not_signal_csv"
    assert statuses["image.png"]["reason"] == "unsupported_ext"
    assert statuses["EMPTY_signal.csv"]["status"] == "empty"
    assert statuses["BAD_signal.csv"]["status"] == "failed"
    assert statuses["READ_signal.csv"]["reason"].startswith("read_error")
    assert statuses["CCC_signal.xlsx"]["engine"] == "auto"

    allowed, allowed_report = inputs.read_and_concat_signal_files(
        tmp_path, allowed_stock_codes={"AAA"}
    )
    assert allowed["stock_code"].tolist() == ["AAA"]
    assert "not_in_allowlist" in set(allowed_report["reason"])


def test_signal_file_reader_returns_empty_frames_when_no_inputs(tmp_path: Path) -> None:
    combined, report = inputs.read_and_concat_signal_files(tmp_path)
    assert combined.empty
    assert report.empty


def test_signal_dict_reader_sorts_filters_reuses_normalized_and_reports_failures() -> None:
    normalized = _signal_frame("AAA.SZ")
    normalized.attrs[SIGNAL_NORMALIZED_ATTR] = True
    frames = {
        "ZZZ.SZ": pd.DataFrame(),
        "NONE.SZ": None,
        "TEXT.SZ": "bad",
        "BAD.SZ": pd.DataFrame({"bad": [1]}),
        "BBB.SZ": _signal_frame("BBB.SZ"),
        "AAA.SZ": normalized,
    }
    combined, report = inputs.read_and_concat_signal_dict(frames)
    assert combined["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    statuses = report.set_index("stock")[["status", "reason"]].to_dict(orient="index")
    assert statuses["NONE.SZ"]["reason"] == "df_is_none"
    assert statuses["TEXT.SZ"]["reason"].startswith("not_a_dataframe")
    assert statuses["ZZZ.SZ"]["status"] == "empty"
    assert statuses["BAD.SZ"]["reason"].startswith("invalid_signal_df")

    filtered, filtered_report = inputs.read_and_concat_signal_dict(
        frames, allowed_stock_codes={"BBB.SZ"}
    )
    assert filtered["stock_code"].tolist() == ["BBB.SZ"]
    assert filtered_report["stock"].tolist() == ["BBB.SZ"]


def test_signal_dict_reader_can_skip_report_and_return_empty_combination() -> None:
    combined, report = inputs.read_and_concat_signal_dict(
        {"EMPTY.SZ": pd.DataFrame(), "NONE.SZ": None},
        build_report=False,
    )
    assert combined.empty
    assert report.empty
