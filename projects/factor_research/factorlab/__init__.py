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
    "attach_factor_module": "projects.factor_research.factorlab.bridge",
    "attach_factor_modules": "projects.factor_research.factorlab.bridge",
    "attach_registered_factors": "projects.factor_research.factorlab.bridge",
    "FactorRegistry": "projects.factor_research.factorlab.registry",
    "FactorResearchRunner": "projects.factor_research.factorlab.runner",
    "FactorEvaluationRequest": "projects.factor_research.factorlab.schema",
    "FactorEvaluationResult": "projects.factor_research.factorlab.schema",
    "FactorRegistryEntry": "projects.factor_research.factorlab.schema",
    "evaluate_factor_quality_gates": "projects.factor_research.factorlab.selector",
}


def __getattr__(name: str):
    module_name = _SYMBOL_TO_MODULE.get(name)
    if not module_name:
        raise AttributeError(name)
    module = import_module(module_name)
    return getattr(module, name)
