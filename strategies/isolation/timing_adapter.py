"""Trusted timing readers supply data; user formulas remain in the worker."""

import re

import numpy as np
import pandas as pd

from strategies.timing import normalize_timing_input, read_board_timing_frame, read_index_timing_frame

from .client import IsolationExecutionError
from .frame_codec import frame_payload, received_frame

_FIELDS = {"trade_date", "open", "high", "low", "close", "volume", "amount", "pre_close", "pct_chg"}


class TimingPort:
    def __init__(self, session, metadata):
        self.session, self.metadata = session, metadata

    def _input(self, kind, code, stock_code):
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", code):
            raise IsolationExecutionError("candidate_timing_symbol_invalid")
        columns = self.metadata.get("index_timing_columns" if kind == "index" else "board_timing_columns")
        if columns is not None and (type(columns) is not list or not set(columns) <= _FIELDS):
            raise IsolationExecutionError("candidate_timing_fields_invalid")
        frame = (
            read_index_timing_frame(code, stock_code, columns=columns)
            if kind == "index"
            else read_board_timing_frame(code, columns=columns)
        )
        return normalize_timing_input(frame, code=code, source=kind)

    def _call(self, kind, code, stock_code, frame):
        result = self.session.call("timing", kind=kind, code=code, stock_code=stock_code, frame=frame_payload(frame))
        if set(result) != {"frame"}:
            raise IsolationExecutionError("candidate_timing_result_invalid")
        output = received_frame(result["frame"], expected_rows=len(frame))
        if (
            not output.index.equals(frame.index)
            or "trade_date" not in output
            or not output["trade_date"].equals(frame["trade_date"])
        ):
            raise IsolationExecutionError("candidate_timing_rows_invalid")
        name = "time_ok" if kind == "index" else "board_time_ok"
        if name not in output or output[name].dtype != np.dtype(bool):
            raise IsolationExecutionError("candidate_timing_flags_invalid")
        return output[name].to_numpy(copy=True)

    def _build(self, kind, code, stock_code):
        frame = self._input(kind, code, stock_code)
        flags = self._call(kind, code, stock_code, frame)
        if len(frame) > 1:
            count = max(1, int(len(frame) * 0.7))
            prefix = self._call(kind, code, stock_code, frame.iloc[:count].copy())
            if not np.array_equal(flags[:count], prefix):
                raise IsolationExecutionError("candidate_timing_causality_failed")
        output = pd.DataFrame({"trade_date": frame["trade_date"].to_numpy(copy=True), "time_ok": flags})
        if kind == "board":
            output["board_time_ok"] = flags
        return output

    def index(self, stock_code):
        return self._build("index", self.metadata.get("index_code", "399006.SZ"), stock_code)

    def board(self, code):
        return self._build("board", code, "")
