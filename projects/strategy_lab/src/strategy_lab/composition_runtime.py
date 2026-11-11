"""A composition adapter using the normal framework FeatureBatch/SignalBatch hooks."""

from __future__ import annotations

import hashlib
from types import MappingProxyType

import numpy as np

from .api import BatchSignalStrategy
from .expressions import parameter_names
from .identity import digest
from .operators import BUILTIN_OPERATORS, OperatorContext


def _readonly(value):
    result = np.asarray(value).view()
    result.flags.writeable = False
    return result


def _bound(node, values):
    if isinstance(node, dict):
        if set(node) == {"param"}:
            return {"constant": values[node["param"]]}
        result = {key: _bound(item, values) for key, item in node.items() if key != "params"}
        if "params" in node:
            result["params"] = {
                name: values[value["param"]] if isinstance(value, dict) else value
                for name, value in node["params"].items()
            }
        return result
    if isinstance(node, list):
        return [_bound(item, values) for item in node]
    return node


def _column(node, values):
    return "slab_" + digest(_bound(node, values))


def _materialized(logic, operators):
    """Maximal numeric/custom subtrees are feature-stage outputs, not signals."""
    nodes = {}

    def visit(node):
        if "op" not in node:
            return
        operator = operators[node["op"]]
        if operator.output_type == "number" or node["op"] not in BUILTIN_OPERATORS:
            nodes[digest(node)] = node
        else:
            for arg in node["args"]:
                visit(arg)

    for root in logic.values():
        visit(root)
    return list(nodes.values())


class Evaluator:
    def __init__(self, strategy, panel, *, feature_stage):
        self.strategy = strategy
        self.panel = panel
        self.values = strategy.parameters
        self.operators = strategy._composition_operators
        self.feature_stage = feature_stage
        self.local = {}
        self.bank = strategy._feature_bank
        self.panel_key = self.bank._panel_key(panel) if feature_stage and self.bank.max_bytes else "uncached"
        self.context = OperatorContext(
            row_count=panel.row_count,
            stock_ids=_readonly(panel.stock_id_by_row),
            date_ids=_readonly(panel.date_id_by_row),
            eligible=_readonly(panel.universe_eligible) if panel.universe_eligible is not None else None,
        )

    def evaluate(self, node):
        if "field" in node:
            array = _readonly(self.panel.column(node["field"]))
            if array.dtype.kind not in "iuf":
                raise TypeError(f"composition field must be numeric without string/bool coercion: {node['field']}")
            return array
        if "constant" in node:
            return np.broadcast_to(np.asarray(node["constant"]), (self.panel.row_count,))
        if "param" in node:
            return np.broadcast_to(np.asarray(self.values[node["param"]]), (self.panel.row_count,))
        key = _column(node, self.values)
        if key in self.local:
            return self.local[key]
        operator = self.operators[node["op"]]
        materialize = operator.output_type == "number" or node["op"] not in BUILTIN_OPERATORS
        if not self.feature_stage and materialize:
            result = _readonly(self.panel.column(key))
        else:

            def compute():
                inputs = tuple(self.evaluate(arg) for arg in node["args"])
                parameters = {
                    name: self.values[value["param"]] if isinstance(value, dict) else value
                    for name, value in node.get("params", {}).items()
                }
                return operator.function(self.context, inputs, MappingProxyType(parameters))

            if self.feature_stage:
                result = self.bank.get_node(
                    context=self.strategy._feature_context_identity,
                    source=self.strategy._batch_source_identity,
                    panel_key=self.panel_key,
                    node=_bound(node, self.values),
                    row_count=self.panel.row_count,
                    output_type=operator.output_type,
                    compute=compute,
                )
            else:
                result = _readonly(compute())
                if result.ndim != 1 or len(result) != self.panel.row_count or result.dtype.kind != "b":
                    raise TypeError("signal composition must produce aligned boolean arrays")
        self.local[key] = result
        return result


class CompositionSignalStrategy(BatchSignalStrategy):
    """Only the library and metadata are authored; lifecycle belongs to this adapter."""

    def compute_features(self, panel):
        from strategies.api import FeatureBatch

        evaluator = Evaluator(self, panel, feature_stage=True)
        columns = {
            _column(node, self.parameters): evaluator.evaluate(node).copy()
            for node in _materialized(self._composition_logic, self._composition_operators)
        }
        return FeatureBatch(columns=columns)

    def compute_signals(self, panel):
        from strategies.api import SignalBatch

        evaluator = Evaluator(self, panel, feature_stage=False)
        buy = evaluator.evaluate(self._composition_logic["buy"]).copy()
        sell = evaluator.evaluate(self._composition_logic["sell"]).copy()
        score = np.asarray(evaluator.evaluate(self._composition_logic["score"]))
        finite = np.isfinite(score)
        buy &= finite
        score = np.where(finite, score, 0)
        fingerprint = hashlib.sha256()
        for values in (panel.stock_id_by_row, panel.date_id_by_row, panel.universe_eligible, buy, sell, score):
            if values is not None:
                array = np.ascontiguousarray(values)
                fingerprint.update(array.dtype.str.encode())
                fingerprint.update(memoryview(array).cast("B"))
        self._composition_signal_fingerprint = fingerprint.hexdigest()
        self._composition_buy_rows = int(np.count_nonzero(buy))
        self._composition_sell_rows = int(np.count_nonzero(sell))
        return SignalBatch(buy_raw=buy, sell_raw=sell, columns={"composition_score": score})


def active_parameters(logic, defaults):
    return {name: defaults[name] for name in sorted(parameter_names(logic), key=str.casefold)}
