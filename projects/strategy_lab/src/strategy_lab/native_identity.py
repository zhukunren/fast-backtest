"""Conservative source-backed wiring identity; never Python equivalence proof."""

from __future__ import annotations

import ast
import copy
import inspect
import textwrap
from collections import OrderedDict
from pathlib import Path

from .identity import digest


def numeric_shape(value):
    if type(value) in {int, float}:
        return "<numeric_parameter>"
    if isinstance(value, dict):
        return {key: numeric_shape(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [numeric_shape(item) for item in value]
    return value


class FunctionShapes:
    def __init__(self, module, path):
        self.module, self.path = module, Path(path).resolve()
        self.cache = OrderedDict()
        self.verified = OrderedDict()

    def resolve(self, reference):
        if not isinstance(reference, str) or any(
            part.startswith("_") and part.startswith("__") for part in reference.split(".")
        ):
            raise ValueError("function references must name local functions")
        target = self.module
        for part in reference.split("."):
            target = getattr(target, part)
        if inspect.ismethod(target):
            target = target.__func__
        verified_key = (target, target.__code__) if inspect.isfunction(target) else None
        if verified_key in self.verified:
            self.verified.move_to_end(verified_key)
            return target
        if not inspect.isfunction(target) or Path(inspect.getsourcefile(target) or "").resolve() != self.path:
            raise ValueError(f"assembly function must be self-contained: {reference}")
        self.verified[verified_key] = True
        if len(self.verified) > 4096:
            self.verified.popitem(last=False)
        return target

    def shape(self, reference, parameter_names=()):
        target = self.resolve(reference)
        return self._shape(target, frozenset(parameter_names), ())

    def _shape(self, target, parameter_names, stack):
        key = (target, target.__code__, parameter_names)
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        if target in stack:
            return "recursive_local_function"
        node = copy.deepcopy(ast.parse(textwrap.dedent(inspect.getsource(target))).body[0])
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            raise ValueError("assembly references need inspectable Python function definitions")
        node.name = "local_function"
        node.decorator_list = []
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
            if isinstance(node.body[0].value.value, str):
                node.body.pop(0)
        locals_ = {}
        for item in ast.walk(node):
            if isinstance(item, ast.arg):
                locals_.setdefault(item.arg, f"local_{len(locals_)}")
            elif isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store):
                locals_.setdefault(item.id, f"local_{len(locals_)}")
        for item in ast.walk(node):
            if isinstance(item, ast.arg):
                item.arg = locals_[item.arg]
            elif isinstance(item, ast.Name):
                if item.id in locals_:
                    item.id = locals_[item.id]
                else:
                    helper = target.__globals__.get(item.id)
                    if inspect.isfunction(helper) and Path(inspect.getsourcefile(helper) or "").resolve() == self.path:
                        item.id = "function_" + self._shape(helper, parameter_names, (*stack, target))
            elif isinstance(item, ast.Constant):
                if type(item.value) in {int, float}:
                    item.value = "<numeric_parameter>"
                elif isinstance(item.value, str) and item.value in parameter_names:
                    item.value = "<parameter_name>"
        value = digest(ast.dump(node, include_attributes=False))
        self.cache[key] = value
        if len(self.cache) > 4096:
            self.cache.popitem(last=False)
        return value

    def bind(self, value, parameter_names):
        """Replace declared function references by code shapes; never evaluate a formula."""
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                result[key] = (
                    self.shape(item, parameter_names) if key == "function" else self.bind(item, parameter_names)
                )
            return result
        if isinstance(value, (tuple, list)):
            return [self.bind(item, parameter_names) for item in value]
        return numeric_shape(value)


def native_contract_shape(descriptor):
    strategy = descriptor.spec.to_dict()
    for key in (
        "name",
        "hypothesis",
        "universe_assumption",
        "validation",
        "expected_market_regimes",
        "runtime_parameters",
    ):
        strategy.pop(key, None)
    advanced = descriptor.advanced.to_dict()
    advanced.pop("strategy_parameter_specs", None)
    return numeric_shape(
        {
            "execution_mode": descriptor.plan.execution_mode,
            "strategy": strategy,
            "risk": descriptor.risk_control.to_dict(),
            "advanced": advanced,
        }
    )
