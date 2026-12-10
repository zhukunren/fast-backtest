"""A private batch mapping must release consumed source buffers while author arrays stay isolated."""

from __future__ import annotations

import weakref
from types import MappingProxyType

import numpy as np
import pandas as pd
import pytest

from quant_runtime.features import FeatureGraph, FeatureNodeSpec
from quant_runtime.features.kernels import ArrayBatchKernel
from quant_runtime.planning import FeatureCompiler
from quant_runtime.planning.node_execution import FeatureNodeExecutor
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import BaseColumnStore, BaseRef, FeatureRef


def _plan(builder):
    source = BaseRef("close")
    kernel = ArrayBatchKernel("lifetime", (source,), ("a", "b", "c"), builder)
    graph = FeatureGraph()
    for name in kernel.output_names:
        graph.add_node(
            FeatureNodeSpec(
                node_id=name,
                operation_id="extension:lifetime",
                inputs=(source,),
                output=FeatureRef(name),
                required_raw_fields=("close",),
                scope="stock",
                custom_kernel=kernel,
                export=True,
            )
        )
    space = RowSpace.from_frame(
        pd.DataFrame({"stock_code": ["A"] * 4, "trade_date": pd.date_range("2024-01-01", periods=4)})
    )
    base = BaseColumnStore(space)
    base.register(source, np.arange(4.0))
    return FeatureCompiler().compile(graph), base.seal()


def test_consumed_batch_source_is_released_before_the_next_outputs_finish(monkeypatch):
    references = {}
    calls = []

    def build(values, _space):
        calls.append(1)
        outputs = {name: values["close"] + offset for offset, name in enumerate(("a", "b", "c"))}
        references.update({name: weakref.ref(value) for name, value in outputs.items()})
        return outputs

    original = FeatureNodeExecutor._compute

    def inspect_lifetime(self, node, inputs):
        if node.output.name == "c":
            assert references["a"]() is None
            batch, _ = self.batch_results[id(node.custom_kernel)]
            assert tuple(batch) == ("c",)
        return original(self, node, inputs)

    monkeypatch.setattr(FeatureNodeExecutor, "_compute", inspect_lifetime)
    plan, base = _plan(build)
    result = plan.execute(base)
    assert calls == [1]
    for offset, name in enumerate(("a", "b", "c")):
        np.testing.assert_array_equal(result.get(FeatureRef(name)), np.arange(4.0) + offset)


@pytest.mark.parametrize("immutable_mapping", [False, True])
def test_batch_lifetime_does_not_mutate_author_mapping_or_borrow_author_arrays(immutable_mapping):
    outputs = {name: np.arange(4.0) + offset for offset, name in enumerate(("a", "b", "c"))}
    mapping = MappingProxyType(outputs) if immutable_mapping else outputs
    plan, base = _plan(lambda _values, _space: mapping)
    result = plan.execute(base)
    assert tuple(outputs) == ("a", "b", "c")
    for offset, name in enumerate(outputs):
        stored = result.get(FeatureRef(name))
        assert not np.shares_memory(stored, outputs[name])
        outputs[name][:] = -99.0
        np.testing.assert_array_equal(stored, np.arange(4.0) + offset)
