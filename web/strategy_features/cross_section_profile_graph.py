"""Feature graph construction for cross-sectional profiles."""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial

from strategies.api import SharedFeatureGraph as FeatureGraph
from strategies.api import SharedFeatureNodeSpec as FeatureNodeSpec
from strategies.api import SharedFeatureRef as FeatureRef
from strategies.native_feature_runtime import make_native_date_feature_node, make_native_stock_feature_graph

from .cross_section_profile_date import _date_state_features
from .cross_section_profile_shared import (
    ACCELERATION_DATE_OUTPUTS,
    ACCELERATION_STOCK_OUTPUTS,
    BREADTH_ROTATION_DATE_OUTPUTS,
    BREADTH_ROTATION_STOCK_OUTPUTS,
    COMPRESSION_OUTPUTS,
    COMPRESSION_STOCK_OUTPUTS,
    INTRADAY_DATE_OUTPUTS,
    INTRADAY_STOCK_OUTPUTS,
    TREND_REPAIR_DATE_OUTPUTS,
    TREND_REPAIR_STOCK_OUTPUTS,
)
from .cross_section_profile_stock import _cross_section_stock_features


def _make_date_wave_graph(
    *, kernel_id: str, family: str, stock_output_names: Sequence[str], date_output_names: Sequence[str]
) -> FeatureGraph:
    stock_names = tuple(stock_output_names)
    date_names = tuple(date_output_names)
    stock_builder = partial(_cross_section_stock_features, output_names=stock_names, family=family)
    graph = make_native_stock_feature_graph(
        kernel_id=f"{kernel_id}_stock",
        input_names=("stock_code", "open", "high", "low", "close", "volume", "amount"),
        output_names=stock_names,
        builder=stock_builder,
        lookback=120,
        warmup=120,
    )
    date_builder = partial(_date_state_features, family=family, output_names=date_names)
    date_kernel = make_native_date_feature_node(
        kernel_id=f"{kernel_id}_date",
        input_names=stock_names,
        output_names=date_names,
        builder=date_builder,
        halo=20,
        parallel_builder=date_builder,
    )
    stock_refs = tuple(node.output for node in graph.nodes)

    for date_name in date_names:
        node_id = f"{kernel_id}_date:{date_name}"
        graph.add_node(
            FeatureNodeSpec(
                node_id=node_id,
                operation_id="extension:native_date_feature_batch",
                inputs=stock_refs,
                output=FeatureRef(date_name, node_id=node_id, dtype="float64"),
                lookback=20,
                warmup=0,
                scope="date",
                output_dtype="float64",
                custom_kernel=date_kernel,
                row_space="panel",
                pure=True,
                scratch_bytes_per_row=16,
                export=True,
                output_stage="feature",
            )
        )
    return graph.freeze()


def make_breadth_rotation_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="breadth_rotation",
        stock_output_names=BREADTH_ROTATION_STOCK_OUTPUTS,
        date_output_names=BREADTH_ROTATION_DATE_OUTPUTS,
    )


def make_acceleration_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="acceleration",
        stock_output_names=ACCELERATION_STOCK_OUTPUTS,
        date_output_names=ACCELERATION_DATE_OUTPUTS,
    )


def make_intraday_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="intraday",
        stock_output_names=INTRADAY_STOCK_OUTPUTS,
        date_output_names=INTRADAY_DATE_OUTPUTS,
    )


def make_trend_repair_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="trend_repair",
        stock_output_names=TREND_REPAIR_STOCK_OUTPUTS,
        date_output_names=TREND_REPAIR_DATE_OUTPUTS,
    )


def make_compression_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return _make_date_wave_graph(
        kernel_id=kernel_id,
        family="compression",
        stock_output_names=COMPRESSION_STOCK_OUTPUTS,
        date_output_names=COMPRESSION_OUTPUTS,
    )
