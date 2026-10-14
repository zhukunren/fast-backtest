"""Rebuild declarations with the existing compiler; remote custom code only."""

import hashlib

import numpy as np

from strategies.api import (
    ParamRef,
    SharedArrayBatchKernel,
    SharedBaseRef,
    SharedFeatureGraph,
    SharedFeatureNodeSpec,
    SharedFeatureRef,
)

from .client import IsolationExecutionError
from .protocol import received_columns

_NODE_FIELDS = {
    "node_id",
    "operation_id",
    "inputs",
    "output",
    "params",
    "required_raw_fields",
    "lookback",
    "warmup",
    "scope",
    "output_dtype",
    "null_policy",
    "row_space",
    "tie_policy",
    "reduction",
    "observation_time",
    "observation_semantics",
    "scratch_bytes_per_row",
    "export",
    "output_stage",
    "kernel_key",
    "kernel_outputs",
}


def _ref(value):
    if type(value) is not dict or type(value.get("name")) is not str:
        raise IsolationExecutionError("candidate_graph_reference_invalid")
    if set(value) == {"kind", "name"} and value["kind"] == "base":
        return SharedBaseRef(value["name"])
    if set(value) == {"kind", "name", "node_id", "dtype"} and value["kind"] == "feature":
        if type(value["node_id"]) is str and type(value["dtype"]) is str:
            return SharedFeatureRef(value["name"], node_id=value["node_id"], dtype=value["dtype"])
    raise IsolationExecutionError("candidate_graph_reference_invalid")


def _params(value):
    if type(value) is dict and "$parameter" in value:
        if set(value) != {"$parameter"} or type(value["$parameter"]) is not str:
            raise IsolationExecutionError("candidate_parameter_reference_invalid")
        return ParamRef(value["$parameter"])
    if type(value) is dict:
        return {key: _params(item) for key, item in value.items()}
    if type(value) is list:
        return [_params(item) for item in value]
    return value


def _remote_kernel(node, inputs, session, digest):
    outputs = node["kernel_outputs"]
    if type(outputs) is not list or not outputs or not all(type(name) is str for name in outputs):
        raise IsolationExecutionError("candidate_graph_outputs_invalid")
    identity = node["node_id"]

    def execute(values, row_space):
        result = session.call(
            "node",
            node_id=identity,
            rows=int(row_space.n_rows),
            columns=dict(values),
            stock_ids=np.asarray(row_space.asset_id_by_row, dtype="int64"),
            date_ids=np.asarray(row_space.date_id_by_row, dtype="int64"),
        )
        if set(result) != {"columns"}:
            raise IsolationExecutionError("candidate_graph_result_invalid")
        columns = received_columns(result["columns"], expected_rows=int(row_space.n_rows))
        if tuple(columns) != tuple(outputs):
            raise IsolationExecutionError("candidate_graph_output_ownership_invalid")
        return columns

    return SharedArrayBatchKernel(
        kernel_id=f"isolated:{digest}:{identity}",
        inputs=inputs,
        output_names=tuple(outputs),
        executor=execute,
        source_hash=hashlib.sha256((digest + identity).encode()).hexdigest(),
    )


def _validate_node(node):
    if type(node) is not dict or set(node) != _NODE_FIELDS:
        raise IsolationExecutionError("candidate_graph_node_invalid")
    if type(node["inputs"]) is not list or type(node["params"]) is not dict:
        raise IsolationExecutionError("candidate_graph_inputs_invalid")
    for name in (
        "node_id",
        "operation_id",
        "scope",
        "output_dtype",
        "null_policy",
        "row_space",
        "tie_policy",
        "reduction",
        "observation_time",
        "observation_semantics",
        "output_stage",
    ):
        if type(node[name]) is not str:
            raise IsolationExecutionError("candidate_graph_field_invalid")
    for name in ("lookback", "warmup", "scratch_bytes_per_row"):
        if type(node[name]) is not int or node[name] < 0:
            raise IsolationExecutionError("candidate_graph_field_invalid")
    if type(node["export"]) is not bool or node["output_stage"] != "feature":
        raise IsolationExecutionError("candidate_graph_stage_invalid")
    if type(node["required_raw_fields"]) is not list or not all(type(x) is str for x in node["required_raw_fields"]):
        raise IsolationExecutionError("candidate_graph_fields_invalid")


def isolated_graph(declaration, *, session, digest):
    if type(declaration) is not dict or set(declaration) != {"kind", "nodes"} or declaration["kind"] != "graph":
        raise IsolationExecutionError("candidate_graph_declaration_invalid")
    if type(declaration["nodes"]) is not list or not declaration["nodes"]:
        raise IsolationExecutionError("candidate_graph_nodes_invalid")
    graph, kernels = SharedFeatureGraph(), {}
    for node in declaration["nodes"]:
        _validate_node(node)
        inputs, output = tuple(_ref(ref) for ref in node["inputs"]), _ref(node["output"])
        kernel = None
        key = node["kernel_key"]
        if key is not None:
            if type(key) is not int or key < 0:
                raise IsolationExecutionError("candidate_graph_kernel_invalid")
            if key not in kernels:
                kernels[key] = _remote_kernel(node, inputs, session, digest)
            kernel = kernels[key]
            if kernel.inputs != inputs or kernel.output_names != tuple(node["kernel_outputs"]):
                raise IsolationExecutionError("candidate_graph_kernel_ownership_invalid")
        # The existing compiler validates every standard operation against its
        # own registry. Candidate callbacks never become native operators.
        graph.add_node(
            SharedFeatureNodeSpec(
                node_id=node["node_id"],
                operation_id=node["operation_id"] if kernel is None else "extension:isolated",
                inputs=inputs,
                output=output,
                params=_params(node["params"]),
                custom_kernel=kernel,
                required_raw_fields=tuple(node["required_raw_fields"]),
                lookback=node["lookback"],
                warmup=node["warmup"],
                scope=node["scope"],
                output_dtype=node["output_dtype"],
                null_policy=node["null_policy"],
                row_space=node["row_space"],
                tie_policy=node["tie_policy"],
                reduction=node["reduction"],
                observation_time=node["observation_time"],
                observation_semantics=node["observation_semantics"],
                export=node["export"],
                output_stage=node["output_stage"],
                scratch_bytes_per_row=node["scratch_bytes_per_row"],
                pure=kernel is None,
                deterministic=kernel is None,
            )
        )
    return graph.freeze()
