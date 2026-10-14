"""DataFrame transport with typed vectors and an explicit aligned index."""

import numpy as np
import pandas as pd

from .protocol import IsolationProtocolError, received_array, received_columns


def frame_payload(frame):
    if not isinstance(frame, pd.DataFrame) or not frame.columns.is_unique or isinstance(frame.index, pd.MultiIndex):
        raise IsolationProtocolError("invalid frame schema")
    if not all(type(name) is str and name.isidentifier() for name in frame.columns):
        raise IsolationProtocolError("invalid frame columns")
    return {
        "rows": len(frame),
        "columns": {name: frame[name].to_numpy(copy=True) for name in frame.columns},
        "index": np.asarray(frame.index),
        "index_name": frame.index.name,
    }


def received_frame(value, *, expected_rows=None):
    if type(value) is not dict or set(value) != {"rows", "columns", "index", "index_name"}:
        raise IsolationProtocolError("invalid frame fields")
    rows = value["rows"]
    if type(rows) is not int or rows < 0 or expected_rows is not None and rows != expected_rows:
        raise IsolationProtocolError("invalid frame row count")
    name = value["index_name"]
    if name is not None and type(name) is not str:
        raise IsolationProtocolError("invalid frame index name")
    columns = received_columns(value["columns"], expected_rows=rows)
    index = received_array(value["index"], expected_rows=rows)
    return pd.DataFrame(columns, index=pd.Index(index, name=name), copy=True)
