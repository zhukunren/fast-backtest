"""Bounded JSON and typed array transport; no Python object deserialization."""

from __future__ import annotations

import base64
import json
import math
import sys
from collections.abc import Mapping

import numpy as np

PROTOCOL_VERSION = 2
MAX_MESSAGE_BYTES = 32 * 1024**2
MAX_FRAME_BYTES = 1024**2
MAX_ROWS = 2**31 - 1
_DTYPES = frozenset(
    {
        "bool",
        "int8",
        "uint8",
        "int16",
        "uint16",
        "int32",
        "uint32",
        "int64",
        "uint64",
        "float32",
        "float64",
        "datetime64[ns]",
    }
)


class IsolationProtocolError(ValueError):
    pass


def _plain(value: object, depth: int = 0) -> object:
    if depth > 12:
        raise IsolationProtocolError("message nesting exceeds limit")
    if value is None or type(value) in {str, bool, int}:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    if type(value) is list:
        return [_plain(item, depth + 1) for item in value]
    if type(value) is dict and all(type(key) is str for key in value):
        return {key: _plain(item, depth + 1) for key, item in value.items()}
    raise IsolationProtocolError("message contains a non-data value")


def encode_message(value: dict) -> bytes:
    encoded = json.dumps(_plain(value), ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_MESSAGE_BYTES:
        raise IsolationProtocolError("message exceeds size limit")
    return encoded + b"\n"


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise IsolationProtocolError("duplicate message field")
        result[key] = value
    return result


def decode_message(encoded: bytes) -> dict:
    if len(encoded) > MAX_MESSAGE_BYTES or not encoded.endswith(b"\n"):
        raise IsolationProtocolError("invalid message framing or size")
    try:
        value = json.loads(encoded, object_pairs_hook=_unique_object)
        if type(value) is not dict:
            raise IsolationProtocolError("message must be an object")
        checked = _plain(value)
        if not isinstance(checked, dict):
            raise IsolationProtocolError("message must be an object")
        return checked
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise IsolationProtocolError("invalid JSON message") from exc


def encode_array(value: np.ndarray) -> dict:
    array = np.asarray(value)
    if array.ndim != 1 or len(array) > MAX_ROWS:
        raise IsolationProtocolError("array shape exceeds contract")
    dtype = str(array.dtype)
    if dtype in _DTYPES:
        data = np.ascontiguousarray(array).tobytes()
        return {"dtype": dtype, "rows": len(array), "data": base64.b64encode(data).decode("ascii")}
    if array.dtype.kind in {"O", "U", "S"}:
        values = [_string_value(item) for item in array.tolist()]
        return {"dtype": "string", "rows": len(array), "values": values}
    raise IsolationProtocolError("array dtype is not allowed")


def decode_array(payload: object, *, expected_rows: int | None = None) -> np.ndarray:
    if type(payload) is not dict:
        raise IsolationProtocolError("array must be a typed object")
    dtype, rows = payload.get("dtype"), payload.get("rows")
    if type(rows) is not int or not 0 <= rows <= MAX_ROWS or (expected_rows is not None and rows != expected_rows):
        raise IsolationProtocolError("array row count does not match contract")
    if dtype == "string":
        if (
            set(payload) != {"dtype", "rows", "values"}
            or type(payload["values"]) is not list
            or len(payload["values"]) != rows
        ):
            raise IsolationProtocolError("invalid string array")
        array: np.ndarray = np.asarray([_received_string_value(item) for item in payload["values"]], dtype=object)
        array.setflags(write=False)
        return array
    if type(dtype) is not str or dtype not in _DTYPES or set(payload) != {"dtype", "rows", "data"}:
        raise IsolationProtocolError("array dtype or fields are not allowed")
    encoded = payload["data"]
    if type(encoded) is not str:
        raise IsolationProtocolError("array data must be base64")
    byte_count = rows * np.dtype(dtype).itemsize
    if len(encoded) != 4 * ((byte_count + 2) // 3):
        raise IsolationProtocolError("array encoded size does not match contract")
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise IsolationProtocolError("invalid array encoding") from exc
    if len(decoded) != byte_count:
        raise IsolationProtocolError("array byte count does not match contract")
    return np.frombuffer(decoded, dtype=np.dtype(dtype))


def _string_value(value):
    if value is None or type(value) is str and len(value) <= 256:
        return value
    if type(value) is float and math.isnan(value):
        return {"missing": "nan"}
    import pandas as pd

    if value is pd.NA:
        return {"missing": "pd_na"}
    raise IsolationProtocolError("object arrays may only contain bounded nullable strings")


def _received_string_value(value):
    if value is None or type(value) is str and len(value) <= 256:
        return value
    if type(value) is dict and value == {"missing": "nan"}:
        return float("nan")
    if type(value) is dict and value == {"missing": "pd_na"}:
        import pandas as pd

        return pd.NA
    raise IsolationProtocolError("invalid nullable string value")


def encode_columns(columns: Mapping[str, np.ndarray]) -> dict:
    if not all(type(name) is str and name.isidentifier() and len(name) <= 256 for name in columns):
        raise IsolationProtocolError("invalid column names")
    return {name: encode_array(values) for name, values in columns.items()}


def decode_columns(payload: object, *, expected_rows: int) -> dict[str, np.ndarray]:
    if type(payload) is not dict:
        raise IsolationProtocolError("invalid column object")
    if not all(type(name) is str and name.isidentifier() and len(name) <= 256 for name in payload):
        raise IsolationProtocolError("invalid column name")
    return {name: decode_array(values, expected_rows=expected_rows) for name, values in payload.items()}


def received_array(value: object, *, expected_rows: int) -> np.ndarray:
    """Validate an array constructed by the local framed decoder only."""
    if type(value) is not np.ndarray or value.ndim != 1 or len(value) != expected_rows or value.flags.writeable:
        raise IsolationProtocolError("invalid received array")
    if str(value.dtype) not in _DTYPES and value.dtype != np.dtype(object):
        raise IsolationProtocolError("invalid received dtype")
    return value


def received_columns(value: object, *, expected_rows: int) -> dict[str, np.ndarray]:
    if type(value) is not dict or not all(
        type(name) is str and name.isidentifier() and len(name) <= 256 for name in value
    ):
        raise IsolationProtocolError("invalid received columns")
    return {name: received_array(array, expected_rows=expected_rows) for name, array in value.items()}


def message_frames(message: dict):
    """Stream one logical message without a whole-message base64 copy."""
    arrays: list[np.ndarray] = []

    def skeleton(value, depth=0):
        if depth > 12:
            raise IsolationProtocolError("message nesting exceeds limit")
        if isinstance(value, np.ndarray):
            if value.ndim != 1 or len(value) > MAX_ROWS:
                raise IsolationProtocolError("array shape exceeds contract")
            index = len(arrays)
            arrays.append(value)
            return {"$array": index}
        if type(value) is dict:
            if "$array" in value:
                raise IsolationProtocolError("reserved transport field")
            return {key: skeleton(item, depth + 1) for key, item in value.items()}
        if type(value) is list:
            return [skeleton(item, depth + 1) for item in value]
        return _plain(value, depth)

    value = skeleton(message)
    yield _frame({"frame": "begin", "value": value, "arrays": len(arrays)})
    for index, array in enumerate(arrays):
        dtype = str(array.dtype) if str(array.dtype) in _DTYPES else "string"
        yield _frame({"frame": "array", "index": index, "dtype": dtype, "rows": len(array)})
        chunk_rows = 256 if dtype == "string" else 32768
        for offset in range(0, len(array), chunk_rows):
            yield _frame(
                {
                    "frame": "chunk",
                    "index": index,
                    "offset": offset,
                    "array": encode_array(array[offset : offset + chunk_rows]),
                }
            )
        yield _frame({"frame": "array_end", "index": index})
    yield _frame({"frame": "end"})


def _frame(value):
    encoded = encode_message(value)
    if len(encoded) > MAX_FRAME_BYTES:
        raise IsolationProtocolError("transport frame exceeds limit")
    return encoded


class MessageAssembler:
    """Strict in-order transfer, bounded decoded storage, no user objects."""

    def __init__(self, *, max_array_bytes: int):
        self.limit = max_array_bytes
        self._value: dict | None = None
        self._arrays: list[np.ndarray] = []
        self._count = 0
        self._bytes = 0
        self._pending: np.ndarray | None = None
        self._offset = 0

    def feed(self, encoded: bytes) -> dict | None:
        if len(encoded) > MAX_FRAME_BYTES:
            raise IsolationProtocolError("transport frame exceeds limit")
        frame = decode_message(encoded)
        kind = frame.get("frame")
        if kind == "begin":
            if self._value is not None or set(frame) != {"frame", "value", "arrays"}:
                raise IsolationProtocolError("invalid transfer start")
            if type(frame["value"]) is not dict or type(frame["arrays"]) is not int or frame["arrays"] < 0:
                raise IsolationProtocolError("invalid transfer declaration")
            self._value, self._count = frame["value"], frame["arrays"]
        elif self._value is None:
            raise IsolationProtocolError("missing transfer start")
        elif kind == "array":
            self._begin_array(frame)
        elif kind == "chunk":
            self._chunk(frame)
        elif kind == "array_end":
            self._end_array(frame)
        elif kind == "end":
            return self._complete(frame)
        else:
            raise IsolationProtocolError("unknown transport frame")
        return None

    def _end_array(self, frame):
        if set(frame) != {"frame", "index"} or type(frame["index"]) is not int or frame["index"] != len(self._arrays):
            raise IsolationProtocolError("invalid array end")
        if self._pending is None or self._offset != len(self._pending):
            raise IsolationProtocolError("incomplete array")
        self._pending.setflags(write=False)
        self._arrays.append(self._pending)
        self._pending = None

    def _complete(self, frame):
        if set(frame) != {"frame"} or self._pending is not None or len(self._arrays) != self._count:
            raise IsolationProtocolError("incomplete transfer")
        used = []

        def restore(value):
            if type(value) is dict and "$array" in value:
                index = value["$array"]
                if set(value) != {"$array"} or type(index) is not int or not 0 <= index < len(self._arrays):
                    raise IsolationProtocolError("invalid array reference")
                used.append(index)
                return self._arrays[index]
            if type(value) is dict:
                return {key: restore(item) for key, item in value.items()}
            if type(value) is list:
                return [restore(item) for item in value]
            return value

        result = restore(self._value)
        if sorted(used) != list(range(self._count)):
            raise IsolationProtocolError("array ownership is not unique")
        self._value = None
        self._arrays = []
        self._count = self._bytes = self._offset = 0
        return result

    def _begin_array(self, frame):
        if set(frame) != {"frame", "index", "dtype", "rows"} or self._pending is not None:
            raise IsolationProtocolError("invalid array declaration")
        index, dtype, rows = frame["index"], frame["dtype"], frame["rows"]
        if type(index) is not int or index != len(self._arrays) or index >= self._count:
            raise IsolationProtocolError("invalid array sequence")
        if type(rows) is not int or not 0 <= rows <= MAX_ROWS or type(dtype) is not str:
            raise IsolationProtocolError("invalid array rows or dtype")
        if dtype not in _DTYPES and dtype != "string":
            raise IsolationProtocolError("invalid array dtype")
        # Charge object pointers here and actual bounded Unicode storage when
        # each string chunk arrives, rather than assuming every stock code has
        # the maximum allowed length.
        self._bytes += rows * (np.dtype(object).itemsize if dtype == "string" else np.dtype(dtype).itemsize) + 128
        if self._bytes > self.limit:
            raise IsolationProtocolError("decoded arrays exceed task budget")
        self._pending = np.empty(rows, dtype=object if dtype == "string" else dtype)
        self._offset = 0

    def _chunk(self, frame):
        if set(frame) != {"frame", "index", "offset", "array"} or self._pending is None:
            raise IsolationProtocolError("invalid array chunk")
        if type(frame["index"]) is not int or frame["index"] != len(self._arrays):
            raise IsolationProtocolError("invalid chunk index")
        if type(frame["offset"]) is not int or frame["offset"] != self._offset:
            raise IsolationProtocolError("invalid chunk order")
        array = decode_array(frame["array"])
        if array.dtype != self._pending.dtype or not len(array) or self._offset + len(array) > len(self._pending):
            raise IsolationProtocolError("invalid chunk dtype or shape")
        if array.dtype == np.dtype(object):
            self._bytes += sum(sys.getsizeof(item) for item in array)
            if self._bytes > self.limit:
                raise IsolationProtocolError("decoded strings exceed task budget")
        self._pending[self._offset : self._offset + len(array)] = array
        self._offset += len(array)
