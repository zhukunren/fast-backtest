from __future__ import annotations

import base64

import numpy as np
import pytest

from strategies.isolation.client import SandboxLimits, container_command
from strategies.isolation.protocol import (
    MAX_FRAME_BYTES,
    IsolationProtocolError,
    MessageAssembler,
    decode_array,
    decode_message,
    encode_array,
    encode_message,
    message_frames,
)


@pytest.mark.parametrize("dtype", ["bool", "int64", "float32", "float64", "datetime64[ns]"])
def test_typed_transport_preserves_dtype_bits_and_readonly_storage(dtype):
    source = np.asarray([0, 1, 2], dtype=dtype)
    result = decode_array(encode_array(source), expected_rows=3)
    assert source.dtype == result.dtype
    assert source.tobytes() == result.tobytes()
    assert result.flags.writeable is False


def test_nonfinite_feature_values_are_data_not_executable_or_lossy_json():
    source = np.asarray([np.nan, np.inf, -np.inf, -0.0])
    encoded = encode_message({"array": encode_array(source)})
    result = decode_array(decode_message(encoded)["array"])
    assert result.tobytes() == source.tobytes()


def test_nullable_text_and_dataframe_index_preserve_data_without_object_deserialization():
    import pandas as pd

    from strategies.isolation.frame_codec import frame_payload, received_frame

    source = pd.DataFrame(
        {"symbol": ["AAA", None, float("nan")], "value": [1.0, 2.0, 3.0]}, index=pd.Index([3, 8, 9], name="rows")
    )
    receiver = MessageAssembler(max_array_bytes=8192)
    result = None
    for frame in message_frames({"frame_data": frame_payload(source)}):
        result = receiver.feed(frame)
    actual = received_frame(result["frame_data"], expected_rows=3)
    pd.testing.assert_frame_equal(actual, source, check_exact=True)
    with pytest.raises(IsolationProtocolError):
        encode_array(np.asarray([{"missing": "nan"}], dtype=object))


@pytest.mark.parametrize(
    "payload",
    [
        {"dtype": "object", "rows": 1, "data": base64.b64encode(b"pickle").decode()},
        {"dtype": "float64", "rows": True, "data": ""},
        {"dtype": "float64", "rows": 1, "data": ""},
        {"dtype": "float64", "rows": 1, "data": base64.b64encode(b"12345678").decode(), "path": "/private"},
        {"dtype": "string", "rows": 1, "values": [7]},
    ],
)
def test_untrusted_array_schema_rejects_objects_bad_sizes_and_extra_fields(payload):
    with pytest.raises(IsolationProtocolError):
        decode_array(payload)


def test_duplicate_and_nonfinite_json_fields_are_rejected():
    for encoded in (b'{"id":"a","id":"b"}\n', b'{"value":NaN}\n', b'{"value":Infinity}\n', b"[]\n"):
        with pytest.raises(IsolationProtocolError):
            decode_message(encoded)


def test_container_has_no_host_mounts_network_or_privileged_execution():
    arguments = container_command("docker", "sha256:" + "a" * 64, "jshs-strategy-" + "b" * 32, SandboxLimits())
    assert arguments[arguments.index("--network") + 1] == "none"
    assert arguments[arguments.index("--user") + 1] == "65534:65534"
    assert arguments[arguments.index("--cap-drop") + 1] == "ALL"
    assert "no-new-privileges=true" in arguments and "--read-only" in arguments
    assert "--mount" not in arguments and "--volume" not in arguments and "--privileged" not in arguments
    assert arguments[arguments.index("--memory") + 1] == arguments[arguments.index("--memory-swap") + 1]
    with pytest.raises(ValueError):
        container_command("docker", "python:latest", "jshs-strategy-" + "b" * 32, SandboxLimits())


def test_chunked_transfer_has_no_whole_message_or_two_million_row_limit():
    source = np.arange(4_200_001, dtype="float64")
    receiver = MessageAssembler(max_array_bytes=64 * 1024**2)
    result = None
    for frame in message_frames({"columns": {"value": source}}):
        assert len(frame) <= MAX_FRAME_BYTES
        result = receiver.feed(frame)
    assert result["columns"]["value"].tobytes() == source.tobytes()
    assert not result["columns"]["value"].flags.writeable


def test_chunked_transfer_charges_all_columns_and_actual_string_storage():
    receiver = MessageAssembler(max_array_bytes=4096)
    with pytest.raises(IsolationProtocolError, match="budget"):
        for frame in message_frames({"a": np.zeros(300), "b": np.zeros(300)}):
            receiver.feed(frame)
    receiver = MessageAssembler(max_array_bytes=1000)
    with pytest.raises(IsolationProtocolError, match="strings"):
        for frame in message_frames({"strings": np.asarray(["x" * 256] * 4, dtype=object)}):
            receiver.feed(frame)


@pytest.mark.parametrize("mutation", ["offset", "index", "dtype", "missing", "reference"])
def test_chunked_transfer_rejects_reorder_shape_truncation_and_forged_references(mutation):
    frames = [decode_message(frame) for frame in message_frames({"values": np.arange(3)})]
    if mutation == "offset":
        frames[2]["offset"] = 1
    elif mutation == "index":
        frames[2]["index"] = True
    elif mutation == "dtype":
        frames[2]["array"] = encode_array(np.arange(3, dtype="float64"))
    elif mutation == "missing":
        frames.pop(2)
    else:
        frames[0]["value"] = {"values": {"$array": True}}
    receiver = MessageAssembler(max_array_bytes=4096)
    with pytest.raises(IsolationProtocolError):
        for frame in frames:
            receiver.feed(encode_message(frame))


@pytest.mark.parametrize(
    "mutation", ["unknown_operation", "negative_shift", "centered", "unknown_field", "kernel_identity"]
)
def test_graph_declarations_cannot_bypass_the_existing_causal_compiler(mutation):
    from strategies.isolation.adapter import isolated_descriptor
    from strategies.isolation.public_graph import SharedBaseRef, SharedFeatureGraph, graph_manifest

    graph = SharedFeatureGraph()
    graph.add("shift", (SharedBaseRef("close"),), output_name="score", params={"periods": 1})
    declaration = graph_manifest(graph)
    node = declaration["nodes"][0]
    if mutation == "unknown_operation":
        node["operation_id"] = "import:private_engine"
    elif mutation == "negative_shift":
        node["params"] = {"periods": -1}
    elif mutation == "centered":
        node["params"] = {"center": True}
    elif mutation == "unknown_field":
        node["trusted"] = True
    else:
        node["kernel_key"] = True
    manifest = {
        "meta": {
            "strategy_contract_version": "2.0",
            "execution_mode": "panel",
            "sort_spec": ["-score"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        },
        "semantics": {},
        "description": {},
        "limits": {},
        "hooks": ["compute_features", "compute_signals"],
        "feature_declaration": declaration,
    }

    class Session:
        def call(self, op, **kwargs):
            assert op == "load"
            return manifest

    with pytest.raises((ValueError, RuntimeError, TypeError)):
        isolated_descriptor(
            source="untrusted_fixture", session=Session(), owner="strategy_library.generated.invalid_graph"
        )
