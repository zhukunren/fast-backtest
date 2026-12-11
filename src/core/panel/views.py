"""Read-only derived columns and quote access over sealed panels."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

import numpy as np

from core.exceptions import StrategyError
from core.panel.contracts import DecisionBatch, FeatureBatch, QuoteStore, SignalBatch
from core.panel.storage import PricePanel, _has_readonly_storage, _readonly


class ColumnStore:
    """Owns derived aligned columns without allowing base-column replacement."""

    __slots__ = ("_columns", "_panel")

    def __init__(self, panel: PricePanel) -> None:
        self._panel = panel
        self._columns: dict[str, np.ndarray] = {}

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._columns)

    @property
    def columns(self) -> Mapping[str, np.ndarray]:
        return MappingProxyType(self._columns)

    def column(self, name: str) -> np.ndarray:
        if name in self._columns:
            return self._columns[name]
        try:
            return self._panel.columns[name]
        except KeyError:
            raise KeyError(f"unknown panel column: {name}") from None

    def register(self, name: str, values: np.ndarray, *, owner: str) -> np.ndarray:
        return self._register(name, values, owner=owner, borrow=False)

    def _register_runtime_output(self, name: str, values: np.ndarray, *, owner: str) -> np.ndarray:
        """Borrow an already sealed runtime result; author registration detaches."""
        return self._register(name, values, owner=owner, borrow=True)

    def _register(self, name: str, values: np.ndarray, *, owner: str, borrow: bool) -> np.ndarray:
        column = str(name).strip()
        if not column:
            raise StrategyError(f"{owner} returned a blank column name")
        if column in self._panel.protected_columns or column in self._columns:
            raise StrategyError(f"{owner} cannot overwrite panel column {column!r}")
        array = np.asarray(values)
        if array.ndim != 1 or len(array) != self._panel.row_count:
            raise StrategyError(
                f"{owner} column {column!r} must be one-dimensional with "
                f"length {self._panel.row_count}; got shape={array.shape}"
            )
        for base in self._panel.columns.values():
            if np.shares_memory(array, base):
                raise StrategyError(f"{owner} column {column!r} shares writable storage with a base column")
        for existing_name, existing in self._columns.items():
            if np.shares_memory(array, existing):
                raise StrategyError(f"{owner} column {column!r} shares storage with {existing_name!r}")
        if borrow:
            if not _has_readonly_storage(array):
                raise StrategyError(f"{owner} must provide sealed runtime storage")
            sealed = array
        else:
            sealed = _readonly(np.array(array, copy=True, order="C"))
        self._columns[column] = sealed
        return sealed

    def register_features(self, batch: FeatureBatch) -> None:
        if not isinstance(batch, FeatureBatch):
            raise StrategyError("compute_features(panel) must return FeatureBatch")
        for name, values in batch.columns.items():
            self.register(name, values, owner="compute_features")

    def register_signals(self, batch: SignalBatch) -> tuple[np.ndarray, np.ndarray]:
        if not isinstance(batch, SignalBatch):
            raise StrategyError("compute_signals(panel) must return SignalBatch")
        buy = self._validate_signal_mask(batch.buy_raw, name="buy_raw")
        sell = self._validate_signal_mask(batch.sell_raw, name="sell_raw")
        for name, values in batch.columns.items():
            self.register(name, values, owner="compute_signals")
        return buy, sell

    def register_decisions(self, batch: DecisionBatch) -> tuple[np.ndarray, np.ndarray]:
        if not isinstance(batch, DecisionBatch):
            raise StrategyError("DecisionProgram must return DecisionBatch")
        buy = self._validate_signal_mask(batch.buy_raw, name="buy_raw")
        sell = self._validate_signal_mask(batch.sell_raw, name="sell_raw")
        for name, values in batch.columns.items():
            self.register(name, values, owner="decision_program")
        return buy, sell

    def _validate_signal_mask(self, values: np.ndarray, *, name: str) -> np.ndarray:
        array = np.asarray(values)
        if array.ndim != 1 or len(array) != self._panel.row_count:
            raise StrategyError(
                f"compute_signals {name} must have length {self._panel.row_count}; got shape={array.shape}"
            )
        if array.dtype != np.dtype(bool):
            raise StrategyError(f"compute_signals {name} must use bool dtype")
        for base in self._panel.columns.values():
            if np.shares_memory(array, base):
                raise StrategyError(f"compute_signals {name} shares storage with a base column")
        return _readonly(np.array(array, copy=True, order="C"))


__all__ = ["ColumnStore", "QuoteStore"]
