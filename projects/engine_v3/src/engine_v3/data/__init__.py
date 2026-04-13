"""Dataset surface for Engine V3."""
from .catalog import DatasetCatalog, DatasetCatalogEntry, InvalidDatasetCatalogError
from .materialization import (
    DatasetInspection,
    DatasetMaterializationPlan,
    MaterializedSlicePlan,
    MaterializedSnapshotSummary,
    build_materialized_slice_plan,
    build_materialization_plan,
    inspect_dataset_entry,
    load_materialized_snapshot_summary,
)
from .loader import (
    MaterializedColumnarLoaderTarget,
    TabularDataset,
    UnsupportedDatasetSourceError,
    load_tabular_dataset,
    resolve_materialized_columnar_loader_target,
)
from .panel import TabularPanel, build_tabular_panel

__all__ = [
    "DatasetCatalog",
    "DatasetCatalogEntry",
    "DatasetInspection",
    "DatasetMaterializationPlan",
    "InvalidDatasetCatalogError",
    "MaterializedColumnarLoaderTarget",
    "MaterializedSlicePlan",
    "MaterializedSnapshotSummary",
    "TabularPanel",
    "TabularDataset",
    "UnsupportedDatasetSourceError",
    "build_materialized_slice_plan",
    "build_materialization_plan",
    "build_tabular_panel",
    "inspect_dataset_entry",
    "load_materialized_snapshot_summary",
    "load_tabular_dataset",
    "resolve_materialized_columnar_loader_target",
]
