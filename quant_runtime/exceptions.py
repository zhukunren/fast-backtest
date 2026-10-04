"""Errors raised by the candidate quantitative runtime."""

from __future__ import annotations


class QuantRuntimeError(Exception):
    """Base error for runtime contract and execution failures."""


class ContractError(QuantRuntimeError, ValueError):
    """A public runtime contract is malformed or internally inconsistent."""


class OwnershipError(ContractError):
    """A column was registered in the wrong store or overwritten."""


class CausalityError(ContractError):
    """A feature graph or custom kernel violates the causal contract."""


class ExecutionError(QuantRuntimeError, RuntimeError):
    """A compiled plan failed while producing an aligned result."""


class EvaluationError(QuantRuntimeError, RuntimeError):
    """A factor evaluation cannot produce a valid result."""


__all__ = [
    "CausalityError",
    "ContractError",
    "EvaluationError",
    "ExecutionError",
    "OwnershipError",
    "QuantRuntimeError",
]
