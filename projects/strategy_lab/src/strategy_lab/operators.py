"""Typed, pure array operators for a frozen composition source owner."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np


@dataclass(frozen=True)
class OperatorContext:
    row_count: int
    stock_ids: np.ndarray
    date_ids: np.ndarray
    eligible: np.ndarray | None


@dataclass(frozen=True)
class Operator:
    """A trusted causal callback: (context, readonly inputs, readonly parameters).

    A date-scoped callback requires feature_scope=cross_section. Declaring this
    contract does not prove a custom callback's causality or native safety.
    """

    input_types: tuple[str, ...]
    output_type: str
    function: Callable
    parameter_names: tuple[str, ...] = ()
    scope: str = "row"
    variadic: bool = False

    def __post_init__(self):
        kinds = {"number", "bool"}
        if self.output_type not in kinds or any(kind not in kinds for kind in self.input_types):
            raise ValueError("operator types must be number or bool")
        if self.scope not in {"row", "stock", "date"} or not callable(self.function):
            raise ValueError("operator needs a callable and row/stock/date scope")
        if self.variadic and len(self.input_types) != 1:
            raise ValueError("variadic operators must declare exactly one repeated input type")
        if len(set(self.parameter_names)) != len(self.parameter_names):
            raise ValueError("duplicate operator parameter names")


def _numeric(operation):
    def compute(context, inputs, parameters):
        with np.errstate(all="ignore"):
            return operation(*inputs)

    return compute


def _compare(operation):
    def compute(context, inputs, parameters):
        left, right = inputs
        return np.isfinite(left) & np.isfinite(right) & operation(left, right)

    return compute


def _all(context, inputs, parameters):
    return np.logical_and.reduce(inputs)


def _any(context, inputs, parameters):
    return np.logical_or.reduce(inputs)


BUILTIN_OPERATORS = {
    "add": Operator(("number", "number"), "number", _numeric(np.add)),
    "subtract": Operator(("number", "number"), "number", _numeric(np.subtract)),
    "multiply": Operator(("number", "number"), "number", _numeric(np.multiply)),
    "divide": Operator(("number", "number"), "number", _numeric(np.divide)),
    "abs": Operator(("number",), "number", _numeric(np.abs)),
    "negate": Operator(("number",), "number", _numeric(np.negative)),
    "greater": Operator(("number", "number"), "bool", _compare(np.greater)),
    "less": Operator(("number", "number"), "bool", _compare(np.less)),
    "greater_equal": Operator(("number", "number"), "bool", _compare(np.greater_equal)),
    "less_equal": Operator(("number", "number"), "bool", _compare(np.less_equal)),
    "equal": Operator(("number", "number"), "bool", _compare(np.equal)),
    "all": Operator(("bool",), "bool", _all, variadic=True),
    "any": Operator(("bool",), "bool", _any, variadic=True),
    "not": Operator(("bool",), "bool", _numeric(np.logical_not)),
}
