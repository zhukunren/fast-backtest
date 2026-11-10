"""Filesystem paths shared by Parquet panel maintenance tools."""

from __future__ import annotations

from pathlib import Path


def dataset_path(output: Path) -> Path:
    return output if output.suffix.lower() == ".parquet" else output.with_suffix(".parquet")


def manifest_path(output: Path) -> Path:
    return dataset_path(output).with_suffix(".manifest.json")


__all__ = ["dataset_path", "manifest_path"]
