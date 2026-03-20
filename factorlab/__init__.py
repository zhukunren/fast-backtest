from __future__ import annotations

from importlib import import_module

__all__ = [
    "attach_factor_module",
    "attach_factor_modules",
    "attach_registered_factors",
    "FactorEvaluationRequest",
    "FactorEvaluationResult",
    "FactorRegistry",
    "FactorRegistryEntry",
    "FactorResearchRunner",
    "evaluate_factor_quality_gates",
]

_SYMBOL_TO_MODULE = {
    "attach_factor_module": "factorlab.bridge",
    "attach_factor_modules": "factorlab.bridge",
    "attach_registered_factors": "factorlab.bridge",
    "FactorRegistry": "factorlab.registry",
    "FactorResearchRunner": "factorlab.runner",
    "FactorEvaluationRequest": "factorlab.schema",
    "FactorEvaluationResult": "factorlab.schema",
    "FactorRegistryEntry": "factorlab.schema",
    "evaluate_factor_quality_gates": "factorlab.selector",
}


def __getattr__(name: str):
    module_name = _SYMBOL_TO_MODULE.get(name)
    if not module_name:
        raise AttributeError(name)
    module = import_module(module_name)
    return getattr(module, name)
