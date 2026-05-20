"""Dataset surface for Engine V3."""
from .catalog import DatasetCatalog, DatasetCatalogEntry, InvalidDatasetCatalogError
from .d2_export import (
    D2_DATASET_ID,
    DEFAULT_D2_SAMPLE_COLUMNS,
    DEFAULT_D2_SAMPLE_END_DATE,
    DEFAULT_D2_SAMPLE_MAX_SYMBOLS,
    DEFAULT_D2_SAMPLE_SCAN_LIMIT,
    DEFAULT_D2_SAMPLE_START_DATE,
    D2SampleExportError,
    D2SampleSnapshotExportResult,
    export_d2_sample_snapshot,
    resolve_d2_sample_symbols,
)
from .materialization import DatasetInspection, DatasetMaterializationPlan, build_materialization_plan, inspect_dataset_entry
from .loader import TabularDataset, UnsupportedDatasetSourceError, load_tabular_dataset
from .panel import TabularPanel, build_tabular_panel
from .snapshot import (
    InvalidSnapshotManifestError,
    MaterializedSnapshotManifest,
    SnapshotColumn,
    SnapshotPartition,
    SnapshotPartitionPreflight,
    SnapshotPreflight,
    preflight_snapshot_manifest,
)

__all__ = [
    "DatasetCatalog",
    "DatasetCatalogEntry",
    "DatasetInspection",
    "DatasetMaterializationPlan",
    "D2_DATASET_ID",
    "DEFAULT_D2_SAMPLE_COLUMNS",
    "DEFAULT_D2_SAMPLE_END_DATE",
    "DEFAULT_D2_SAMPLE_MAX_SYMBOLS",
    "DEFAULT_D2_SAMPLE_SCAN_LIMIT",
    "DEFAULT_D2_SAMPLE_START_DATE",
    "D2SampleExportError",
    "D2SampleSnapshotExportResult",
    "InvalidDatasetCatalogError",
    "InvalidSnapshotManifestError",
    "MaterializedSnapshotManifest",
    "SnapshotColumn",
    "SnapshotPartition",
    "SnapshotPartitionPreflight",
    "SnapshotPreflight",
    "TabularPanel",
    "TabularDataset",
    "UnsupportedDatasetSourceError",
    "build_materialization_plan",
    "build_tabular_panel",
    "export_d2_sample_snapshot",
    "inspect_dataset_entry",
    "load_tabular_dataset",
    "preflight_snapshot_manifest",
    "resolve_d2_sample_symbols",
]
