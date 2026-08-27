"""Explicit extension contract for non-DSL feature calculations."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import inspect
from typing import Callable, Mapping

import numpy as np

from ..exceptions import CausalityError, ContractError, ExecutionError
from ..stores import BaseRef, FeatureRef, LabelRef


@dataclass(frozen=True, slots=True)
class CustomKernel:
    kernel_id: str
    function: Callable[[Mapping[str, np.ndarray], object], object]
    inputs: tuple[BaseRef | FeatureRef, ...]
    output: FeatureRef
    scope: str = "stock"
    lookback: int = 0
    dtype: str = "float64"
    deterministic: bool = True
    source_hash: str = ""

    def __post_init__(self) -> None:
        if not str(self.kernel_id).strip():
            raise ContractError("custom kernel_id is required")
        if not callable(self.function):
            raise ContractError("custom kernel function must be callable")
        forbidden_names = {
            "open",
            "os",
            "pathlib",
            "requests",
            "socket",
            "subprocess",
            "urlopen",
            "environ",
        }
        code = getattr(self.function, "__code__", None)
        if code is not None and forbidden_names.intersection(code.co_names):
            raise CausalityError("CustomKernel cannot perform file, network, process, or environment I/O")
        if getattr(self.function, "__closure__", None):
            raise CausalityError("CustomKernel cannot capture implicit mutable/global state")
        if self.scope not in {"stock", "cross_section"}:
            raise ContractError("custom kernel scope must be stock or cross_section")
        if int(self.lookback) < 0:
            raise ContractError("custom kernel lookback must be non-negative")
        for ref in self.inputs:
            if isinstance(ref, LabelRef):
                raise CausalityError("CustomKernel cannot receive LabelRef")
            if not isinstance(ref, (BaseRef, FeatureRef)):
                raise ContractError(f"unsupported custom kernel input: {type(ref).__name__}")
        if self.output.node_id != self.kernel_id:
            raise ContractError("custom kernel output node_id must equal kernel_id")
        if not self.source_hash:
            try:
                source = inspect.getsource(self.function)
            except (OSError, TypeError):
                source = repr(self.function)
            object.__setattr__(self, "source_hash", hashlib.sha256(source.encode("utf-8")).hexdigest())
        object.__setattr__(self, "inputs", tuple(self.inputs))
        object.__setattr__(self, "lookback", int(self.lookback))

    def execute(self, values: Mapping[str, np.ndarray], row_space: object) -> np.ndarray:
        readonly = {}
        for name, array in values.items():
            value = np.array(array, copy=True)
            value.setflags(write=False)
            readonly[name] = value
        try:
            result = self.function(readonly, row_space)
        except Exception as exc:
            raise ExecutionError(f"custom kernel {self.kernel_id} failed: {exc}") from exc
        output = np.asarray(result, dtype=self.dtype)
        if output.ndim != 1 or len(output) != int(row_space.n_rows):
            raise ContractError(
                f"custom kernel {self.kernel_id} must return one array of length {row_space.n_rows}"
            )
        owned = np.array(output, copy=True)
        owned.setflags(write=False)
        return owned


__all__ = ["CustomKernel"]
