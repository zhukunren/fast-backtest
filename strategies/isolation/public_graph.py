"""Public graph declarations and worker-local callbacks; no private compiler."""

from dataclasses import dataclass, field
from types import SimpleNamespace


@dataclass(frozen=True)
class SharedBaseRef:
    name: str


@dataclass(frozen=True)
class SharedFeatureRef:
    name: str
    node_id: str = ""
    dtype: str = "float64"


@dataclass(frozen=True)
class ParamRef:
    name: str


@dataclass(frozen=True)
class SharedFeatureNodeSpec:
    node_id: str
    operation_id: str
    inputs: tuple
    output: SharedFeatureRef
    params: dict = field(default_factory=dict)
    required_raw_fields: tuple = ()
    lookback: int = 0
    warmup: int = 0
    scope: str = "stock"
    observation_semantics: str = "available_at_observation"
    output_dtype: str = "float64"
    null_policy: str = "propagate"
    deterministic: bool = True
    kernel_schema_version: str = "kernel-v1"
    custom_kernel: object = None
    row_space: str = "panel"
    tie_policy: str = "stable"
    reduction: str = "none"
    observation_time: str = "available_at_observation"
    pure: bool = True
    scratch_bytes_per_row: int = 0
    export: bool = True
    output_stage: str = "feature"


class SharedFeatureGraph:
    def __init__(self):
        self.nodes = []
        self._frozen = False

    def add_node(self, node):
        if self._frozen or not isinstance(node, SharedFeatureNodeSpec):
            raise ValueError("invalid graph node")
        self.nodes.append(node)
        return node.output

    def add(self, operation_id, inputs, *, output_name, node_id=None, **options):
        identity = node_id or output_name
        output = SharedFeatureRef(output_name, identity, options.get("output_dtype", "float64"))
        return self.add_node(SharedFeatureNodeSpec(identity, operation_id, tuple(inputs), output, **options))

    def freeze(self):
        self._frozen = True
        return self


@dataclass(frozen=True)
class SharedArrayBatchKernel:
    kernel_id: str
    inputs: tuple
    output_names: tuple
    executor: object
    source_hash: str = ""

    def execute_batch(self, values, row_space):
        return self.executor(values, row_space)


def _data(value):
    if isinstance(value, ParamRef):
        return {"$parameter": value.name}
    if isinstance(value, dict):
        return {key: _data(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_data(item) for item in value]
    return value


def _ref(ref):
    if type(ref) is SharedBaseRef:
        return {"kind": "base", "name": ref.name}
    if type(ref) is SharedFeatureRef:
        return {"kind": "feature", "name": ref.name, "node_id": ref.node_id or ref.name, "dtype": ref.dtype}
    raise ValueError("unknown graph reference")


def graph_manifest(graph):
    nodes, kernels = [], []
    for node in graph.nodes:
        kernel = node.custom_kernel
        key = None
        if kernel is not None:
            key = next((index for index, value in enumerate(kernels) if value is kernel), len(kernels))
            if key == len(kernels):
                kernels.append(kernel)
        nodes.append(
            {
                "node_id": node.node_id,
                "operation_id": node.operation_id,
                "inputs": [_ref(ref) for ref in node.inputs],
                "output": _ref(node.output),
                "params": _data(node.params),
                "required_raw_fields": list(node.required_raw_fields),
                "lookback": node.lookback,
                "warmup": node.warmup,
                "scope": node.scope,
                "output_dtype": node.output_dtype,
                "null_policy": node.null_policy,
                "row_space": node.row_space,
                "tie_policy": node.tie_policy,
                "reduction": node.reduction,
                "observation_time": node.observation_time,
                "observation_semantics": node.observation_semantics,
                "scratch_bytes_per_row": node.scratch_bytes_per_row,
                "export": node.export,
                "output_stage": node.output_stage,
                "kernel_key": key,
                "kernel_outputs": list(getattr(kernel, "output_names", (node.output.name,))),
            }
        )
    return {"kind": "graph", "nodes": nodes}


def execute_node(graph, node_id, values, view):
    node = next(node for node in graph.nodes if node.node_id == node_id)
    kernel = node.custom_kernel
    row_space = SimpleNamespace(
        n_rows=view.row_count,
        asset_id_by_row=view.stock_id_by_row,
        stock_id_by_row=view.stock_id_by_row,
        date_id_by_row=view.date_id_by_row,
    )
    if callable(getattr(kernel, "execute_batch", None)):
        result = kernel.execute_batch(values, row_space)
    elif callable(getattr(kernel, "execute", None)):
        result = kernel.execute(values, row_space)
    else:
        result = kernel(values, row_space)
    columns = getattr(result, "columns", result)
    return columns if isinstance(columns, dict) else {node.output.name: columns}


__all__ = (
    "ParamRef",
    "SharedArrayBatchKernel",
    "SharedBaseRef",
    "SharedFeatureGraph",
    "SharedFeatureNodeSpec",
    "SharedFeatureRef",
)
