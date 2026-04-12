"""Dataset surface for Engine V3."""
from .catalog import DatasetCatalog, DatasetCatalogEntry, InvalidDatasetCatalogError
from .materialization import DatasetInspection, DatasetMaterializationPlan, build_materialization_plan, inspect_dataset_entry
from .loader import TabularDataset, UnsupportedDatasetSourceError, load_tabular_dataset
from .panel import TabularPanel, build_tabular_panel

__all__ = [
    "DatasetCatalog",
    "DatasetCatalogEntry",
    "DatasetInspection",
    "DatasetMaterializationPlan",
    "InvalidDatasetCatalogError",
    "TabularPanel",
    "TabularDataset",
    "UnsupportedDatasetSourceError",
    "build_materialization_plan",
    "build_tabular_panel",
    "inspect_dataset_entry",
    "load_tabular_dataset",
]
