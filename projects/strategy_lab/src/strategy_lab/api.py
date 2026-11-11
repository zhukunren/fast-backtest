"""The batch-author API. Financial and feature types come from strategies.api."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from strategies.api import BaseStrategy, resolve_declared_parameters

from .feature_cache import FeatureBank
from .operators import Operator, OperatorContext

if TYPE_CHECKING:
    from .composition_runtime import CompositionSignalStrategy


class BatchSignalStrategy(BaseStrategy):
    """Fresh strategy state, optional same-owner feature reuse, framework signals.

    Authors implement static build_features(panel, feature_parameters) and the
    normal compute_signals(panel). Additional supported framework hooks remain
    available through inheritance. Do not override compute_features or __init__.
    """

    def __init__(self):
        self._parameters = MappingProxyType(dict(resolve_declared_parameters(self.STRATEGY_META)))
        self._feature_parameter_names = tuple(self._parameters)
        self._batch_source_identity = ""
        self._feature_context_identity = ""
        self._feature_bank = FeatureBank(0)

    @property
    def parameters(self):
        return self._parameters

    def bind_feature_bank(self, bank: FeatureBank, *, context_identity: str) -> None:
        if not self._batch_source_identity or not context_identity:
            raise ValueError("feature reuse requires frozen source and execution-input identity")
        self._feature_bank = bank
        self._feature_context_identity = context_identity

    def compute_features(self, panel):
        parameters = {name: self._parameters[name] for name in self._feature_parameter_names}
        return self._feature_bank.get_or_compute(
            panel=panel,
            context_identity=self._feature_context_identity,
            source_identity=self._batch_source_identity,
            parameters=parameters,
            builder=type(self).build_features,
        )

    @staticmethod
    def build_features(panel, feature_parameters):
        raise NotImplementedError


def __getattr__(name):
    if name == "CompositionSignalStrategy":
        from .composition_runtime import CompositionSignalStrategy

        return CompositionSignalStrategy
    raise AttributeError(name)


__all__ = ["BatchSignalStrategy", "CompositionSignalStrategy", "Operator", "OperatorContext"]
