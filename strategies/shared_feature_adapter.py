"""Typed adapters for panel feature hooks during the resident-plan migration.

The adapter gives an existing deterministic panel feature hook an explicit
input/output contract.  The hook remains the owner of its feature formulas;
the runtime owns graph compilation, node identity, memory lifetime, and
execution.  This is intentionally a batch kernel rather than a legacy
executor fallback, so the same compiled plan is used by all resident callers.
"""

from __future__ import annotations

import hashlib
import inspect
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.panel_contracts import FeatureBatch
from core.panel_native import PanelView
from strategies.api import SharedArrayBatchKernel as ArrayBatchKernel
from strategies.api import SharedBaseRef as BaseRef
from strategies.api import SharedFeatureGraph as FeatureGraph
from strategies.api import SharedFeatureNodeSpec as FeatureNodeSpec
from strategies.api import SharedFeatureRef as FeatureRef


@dataclass(frozen=True, slots=True)
class CompiledPanelHookPlan:
    """An owned panel hook compiled at loading, with no result cache.

    Output columns remain the hook's responsibility, including an empty batch.
    Loading never probes the formula with synthetic data. This is an explicit
    plan kind, not a fallback after graph execution or validation fails.
    """

    owner: str
    source_sha256: str
    hook: Callable[[PanelView], FeatureBatch] = field(repr=False, compare=False)
    partition_parallel_safe: bool = False

    def execute(self, panel: PanelView) -> FeatureBatch:
        result = self.hook(panel)
        if not isinstance(result, FeatureBatch):
            raise DataValidationError(f"{self.owner} feature hook must return FeatureBatch")
        return result

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "strategy_owned_panel_hook",
            "owner": self.owner,
            "source_sha256": self.source_sha256,
            "output_schema": "runtime_validated_feature_batch",
            "result_cache": False,
        }


class HookPanelView:
    """Small read-only panel view accepted by the existing feature hooks."""

    __slots__ = ("_values", "_row_space")

    def __init__(self, values: Mapping[str, np.ndarray], row_space: object) -> None:
        self._values = values
        self._row_space = row_space

    @property
    def row_count(self) -> int:
        return int(getattr(self._row_space, "n_rows"))

    @property
    def stock_id_by_row(self) -> np.ndarray:
        return np.asarray(getattr(self._row_space, "asset_id_by_row"))

    @property
    def date_id_by_row(self) -> np.ndarray:
        return np.asarray(getattr(self._row_space, "date_id_by_row"))

    @property
    def universe_eligible(self) -> np.ndarray | None:
        value = getattr(self._row_space, "eligibility_mask", None)
        if value is None:
            value = getattr(self._row_space, "universe_mask", None)
        return None if value is None else np.asarray(value)

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(self._values)

    def column(self, name: str) -> np.ndarray:
        try:
            return np.asarray(self._values[name])
        except KeyError as exc:
            raise DataValidationError(f"shared panel hook input is missing {name!r}") from exc

    def series(self, name: str) -> pd.Series:
        return pd.Series(self.column(name), copy=False, name=name)

    def stock_slice(self, stock_id: int) -> slice:
        offsets = np.asarray(getattr(self._row_space, "asset_offsets"))
        if stock_id < 0 or stock_id + 1 >= len(offsets):
            raise IndexError(f"stock_id out of range: {stock_id}")
        return slice(int(offsets[stock_id]), int(offsets[stock_id + 1]))

    def date_rows(self, date_id: int) -> np.ndarray:
        offsets = np.asarray(getattr(self._row_space, "date_offsets"))
        rows = np.asarray(getattr(self._row_space, "rows_by_date"))
        if date_id < 0 or date_id + 1 >= len(offsets):
            raise IndexError(f"date_id out of range: {date_id}")
        return rows[int(offsets[date_id]) : int(offsets[date_id + 1])]


def _source_hash(strategy_type: type, output_names: tuple[str, ...]) -> str:
    target = getattr(strategy_type, "compute_features", None)
    try:
        source = inspect.getsource(target)
    except (OSError, TypeError):
        source = repr(getattr(target, "__code__", target))
    return hashlib.sha256(
        repr(
            ("shared-panel-hook-v1", strategy_type.__module__, strategy_type.__qualname__, output_names, source)
        ).encode("utf-8")
    ).hexdigest()


def build_shared_panel_feature_graph(
    strategy_type: type,
    *,
    graph_id: str,
    input_names: Iterable[str],
    output_names: Iterable[str],
    output_dtypes: Mapping[str, str] | None = None,
) -> FeatureGraph:
    """Build one explicit shared graph for a deterministic panel hook.

    A single batch kernel computes the hook's declared feature columns once;
    one graph node per output keeps every column independently addressable for
    cache keys and output boundaries.  Inputs and output order are frozen at
    module load, so omitted dependencies fail at the runtime trust boundary.
    """

    inputs = tuple(
        dict.fromkeys(("stock_code", "trade_date", *(str(name).strip() for name in input_names if str(name).strip())))
    )
    outputs = tuple(dict.fromkeys(str(name).strip() for name in output_names if str(name).strip()))
    if not graph_id.strip() or not inputs and not outputs:
        raise ValueError("shared panel graph requires an id and at least one output")
    if not outputs:
        raise ValueError("shared panel graph requires at least one output")
    dtypes = {str(name): str(dtype) for name, dtype in (output_dtypes or {}).items()}
    raw_refs = tuple(BaseRef(name) for name in inputs)

    def execute(values: Mapping[str, np.ndarray], row_space: object) -> Mapping[str, object]:
        result = strategy_type().compute_features(HookPanelView(values, row_space))
        if not isinstance(result, FeatureBatch):
            raise DataValidationError(f"{strategy_type.__module__} feature hook must return FeatureBatch")
        columns = result.columns
        actual = tuple(str(name) for name in columns)
        if actual != outputs:
            raise DataValidationError(f"shared panel feature columns {actual} do not match declared {outputs}")
        built: dict[str, object] = {}
        for name in outputs:
            values_array = np.asarray(columns[name])
            if values_array.ndim != 1 or len(values_array) != int(getattr(row_space, "n_rows")):
                raise DataValidationError(f"shared panel feature {name!r} is not aligned to the row space")
            built[name] = values_array
        return built

    kernel = ArrayBatchKernel(
        kernel_id=f"{graph_id}:feature_batch",
        inputs=raw_refs,
        output_names=outputs,
        executor=execute,
        source_hash=_source_hash(strategy_type, outputs),
    )
    graph = FeatureGraph()
    for position, name in enumerate(outputs):
        node_id = f"{graph_id}:{position:04d}:{name}"
        graph.add_node(
            FeatureNodeSpec(
                node_id=node_id,
                operation_id="extension:shared_panel_feature_batch",
                inputs=raw_refs,
                output=FeatureRef(name, node_id=node_id, dtype=dtypes.get(name, "float64")),
                required_raw_fields=inputs,
                scope="panel",
                output_dtype=dtypes.get(name, "float64"),
                custom_kernel=kernel,
                row_space="panel",
                pure=True,
                export=True,
                output_stage="feature",
            )
        )
    return graph.freeze()


__all__ = ["CompiledPanelHookPlan", "HookPanelView", "build_shared_panel_feature_graph"]
