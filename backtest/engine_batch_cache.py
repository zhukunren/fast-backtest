"""Identity-keyed feature/signal cache owner for panel batch execution."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, is_dataclass
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from backtest.panel_native import ColumnStore, PricePanel
from core.exceptions import DataValidationError

from .pipeline_result import BatchBacktestResult

if TYPE_CHECKING:
    from core.caching.plan_cache import FeatureCacheKey, SignalCacheKey


@dataclass(frozen=True, slots=True)
class ExecutionCacheContext:
    cache: object
    feature_key: "FeatureCacheKey"
    signal_key: "SignalCacheKey"
    node_cache_identity: Mapping[str, object] | None = None


def _cache_payload(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, pd.DataFrame):
        return {
            "__dataframe__": True,
            "columns": [str(column) for column in value.columns],
            "dtypes": [str(dtype) for dtype in value.dtypes],
            "index": _cache_payload(value.index.tolist()),
            "rows": _cache_payload(list(value.itertuples(index=False, name=None))),
        }
    if isinstance(value, np.ndarray):
        return {
            "__ndarray__": True,
            "dtype": str(value.dtype),
            "shape": list(value.shape),
            "values": _cache_payload(value.tolist()),
        }
    if isinstance(value, np.generic):
        return _cache_payload(value.item())
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        try:
            return _cache_payload(to_dict())
        except Exception:
            pass
    if is_dataclass(value):
        return _cache_payload(asdict(value))
    if isinstance(value, Mapping):
        return {
            str(key): _cache_payload(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        }
    if isinstance(value, (list, tuple)):
        return [_cache_payload(item) for item in value]
    if not isinstance(value, (str, bytes, int, float, bool)) and hasattr(value, "__iter__"):
        return [_cache_payload(item) for item in value]
    if hasattr(value, "__dict__"):
        return _cache_payload(vars(value))
    return value


def _row_space_hash(panel: PricePanel) -> str:
    from core.research_identity import stable_hash

    return stable_hash(
        {
            "stock_codes": list(panel.index.stock_codes),
            "trade_dates": [
                str(value)
                for value in np.datetime_as_string(
                    panel.index.unique_trade_dates,
                    unit="D",
                )
            ],
            "stock_offsets": np.asarray(panel.index.stock_offsets).tolist(),
            "date_offsets": np.asarray(panel.index.date_offsets).tolist(),
        }
    )


def _node_cache_identity_from_snapshot(
    identity: Mapping[str, object],
    *,
    panel: PricePanel,
    start_date: str,
    end_date: str,
    sidecar_hash: str,
) -> Mapping[str, object] | None:
    from core.research_identity import stable_hash

    row_space_hash = _row_space_hash(panel)
    content_sha256 = str(
        identity.get("content_sha256")
        or identity.get("declared_content_sha256")
        or ""
    ).strip()
    required_identity = {
        "dataset_id": identity.get("dataset_id"),
        "content_sha256": content_sha256,
        "manifest_sha256": identity.get("manifest_sha256"),
        "semantic_fingerprint": identity.get("semantic_fingerprint"),
        "source_config_hash": identity.get("source_config_hash"),
        "pit_identity": stable_hash(identity.get("pit_snapshot") or {}),
        "sidecar_hash": sidecar_hash,
        "row_space_hash": row_space_hash,
    }
    if not all(str(value or "").strip() for value in required_identity.values()):
        return None
    return {
        "snapshot_identity": required_identity,
        "row_space_identity": row_space_hash,
        "window": {
            "start_date": str(start_date),
            "end_date": str(end_date),
        },
    }


def build_node_cache_identity(
    ctx,
    *,
    panel: PricePanel,
    start_date: str,
    end_date: str,
    sidecar_payload=None,
) -> Mapping[str, object] | None:
    """Build the identity used by the production node cache.

    The panel batch path deliberately exposes only node-level reuse.  The
    older feature/signal batch cache API remains below for callers that still
    need to inspect or migrate historical cache records, but it is not a
    production execution entry point.
    """

    cache = getattr(ctx, "execution_cache", None)
    if cache is None or not callable(getattr(cache, "get_or_compute_node", None)):
        return None

    from core.panel_identity import panel_data_identity
    from core.research_identity import stable_hash

    try:
        identity = panel_data_identity(ctx.cfg, verify_content=False)
    except Exception:
        return None
    if (
        identity.get("manifest_consistent") is not True
        or identity.get("immutable_snapshot") is not True
    ):
        return None
    sidecar_hash = stable_hash(
        {
            "stock_industry_map": (
                sorted(
                    sidecar_payload.items(),
                    key=lambda item: str(item[0]).casefold(),
                )
                if isinstance(sidecar_payload, dict)
                else None
            ),
            "universe_resolution": _cache_payload(
                getattr(ctx, "universe_resolution", None)
            ),
        }
    )
    return _node_cache_identity_from_snapshot(
        identity,
        panel=panel,
        start_date=start_date,
        end_date=end_date,
        sidecar_hash=sidecar_hash,
    )


def build_execution_cache_context(
    ctx,
    *,
    panel: PricePanel,
    start_date: str,
    end_date: str,
    descriptor,
    spec,
    sidecar_payload=None,
) -> ExecutionCacheContext | None:
    cache = getattr(ctx, "execution_cache", None)
    if cache is None:
        return None
    if not all(
        callable(getattr(cache, name, None))
        for name in ("get_features", "put_features", "get_signal", "put_signal")
    ):
        return None

    from core.caching.plan_cache import (
        FeatureCacheKey,
        PanelSnapshotKey,
        SignalCacheKey,
        parameter_digest,
    )
    from core.panel_identity import panel_data_identity
    from core.research_identity import stable_hash

    try:
        identity = panel_data_identity(ctx.cfg, verify_content=False)
    except Exception:
        return None
    if (
        identity.get("manifest_consistent") is not True
        or identity.get("immutable_snapshot") is not True
    ):
        return None
    plan_hash = str(getattr(getattr(descriptor, "plan", None), "plan_hash", "") or "").strip()
    if not plan_hash:
        return None

    schema_hash = stable_hash(
        [
            (str(name), str(np.asarray(values).dtype))
            for name, values in sorted(
                panel.columns.items(),
                key=lambda item: str(item[0]).casefold(),
            )
        ]
    )
    snapshot = PanelSnapshotKey(
        dataset_id=str(identity.get("dataset_id") or ""),
        manifest_sha256=str(identity.get("manifest_sha256") or ""),
        source_config_hash=str(identity.get("source_config_hash") or ""),
        pit_identity=stable_hash(identity.get("pit_snapshot") or {}),
        sidecar_hash=stable_hash(
            {
                "stock_industry_map": (
                    sorted(
                        sidecar_payload.items(),
                        key=lambda item: str(item[0]).casefold(),
                    )
                    if isinstance(sidecar_payload, dict)
                    else None
                ),
                "universe_resolution": _cache_payload(
                    getattr(ctx, "universe_resolution", None)
                ),
            }
        ),
        schema_hash=schema_hash,
        universe_hash=stable_hash(tuple(panel.index.stock_codes)),
        start_date=str(start_date),
        end_date=str(end_date),
    )
    spec_payload = _cache_payload(spec)
    advanced_payload = _cache_payload(getattr(descriptor, "advanced", None))
    feature_key = FeatureCacheKey(
        snapshot=snapshot,
        strategy_plan_hash=plan_hash,
        parameters_hash=parameter_digest(
            {
                "spec": spec_payload,
                "advanced": advanced_payload,
                "strategy_data_inputs": _cache_payload(
                    getattr(ctx, "strategy_data_inputs", None)
                ),
            }
        ),
    )
    signal_key = SignalCacheKey(
        snapshot=snapshot,
        feature_key_digest=feature_key.digest,
        strategy_plan_hash=plan_hash,
        parameters_hash=parameter_digest(
            {
                "spec": spec_payload,
                "advanced": advanced_payload,
                "execution_policy": _cache_payload(
                    getattr(ctx, "execution_policy", None)
                ),
            }
        ),
    )
    row_space_hash = stable_hash(
        {
            "stock_codes": list(panel.index.stock_codes),
            "trade_dates": [
                str(value)
                for value in np.datetime_as_string(
                    panel.index.unique_trade_dates,
                    unit="D",
                )
            ],
            "stock_offsets": np.asarray(panel.index.stock_offsets).tolist(),
            "date_offsets": np.asarray(panel.index.date_offsets).tolist(),
        }
    )
    content_sha256 = str(
        identity.get("content_sha256")
        or identity.get("declared_content_sha256")
        or ""
    ).strip()
    node_cache_identity: Mapping[str, object] | None = None
    required_node_identity = {
        "dataset_id": identity.get("dataset_id"),
        "content_sha256": content_sha256,
        "manifest_sha256": identity.get("manifest_sha256"),
        "semantic_fingerprint": identity.get("semantic_fingerprint"),
        "source_config_hash": identity.get("source_config_hash"),
        "pit_identity": stable_hash(identity.get("pit_snapshot") or {}),
        "sidecar_hash": snapshot.sidecar_hash,
        "row_space_hash": row_space_hash,
    }
    if all(str(value or "").strip() for value in required_node_identity.values()):
        node_cache_identity = {
            "snapshot_identity": required_node_identity,
            "row_space_identity": row_space_hash,
            "window": {
                "start_date": str(start_date),
                "end_date": str(end_date),
            },
        }
    return ExecutionCacheContext(
        cache=cache,
        feature_key=feature_key,
        signal_key=signal_key,
        node_cache_identity=node_cache_identity,
    )


def _restore_feature_store(
    panel: PricePanel,
    columns,
    *,
    owner: str,
) -> ColumnStore:
    store = ColumnStore(panel)
    for name, values in columns.items():
        store.register(name, values, owner=owner)
    return store


def _restore_signal_store(
    panel: PricePanel,
    cached,
) -> tuple[ColumnStore, np.ndarray, np.ndarray]:
    names = tuple(getattr(cached, "feature_names", ())) + tuple(
        getattr(cached, "signal_names", ())
    )
    columns = getattr(cached, "columns", None)
    if columns is None or tuple(columns) != names:
        raise DataValidationError("signal cache columns do not match its declared stage order")
    store = _restore_feature_store(panel, columns, owner="signal_cache")
    buy_raw = np.asarray(getattr(cached, "buy_raw", None))
    sell_raw = np.asarray(getattr(cached, "sell_raw", None))
    if buy_raw.dtype != np.dtype(bool) or sell_raw.dtype != np.dtype(bool):
        raise DataValidationError("signal cache buy_raw and sell_raw must use bool dtype")
    if len(buy_raw) != panel.row_count or len(sell_raw) != panel.row_count:
        raise DataValidationError("signal cache masks do not match panel row count")
    return store, buy_raw, sell_raw


def restore_cached_batch(
    context: ExecutionCacheContext | None,
    *,
    panel: PricePanel,
    descriptor,
    strategy,
    spec,
    profile_timing: bool,
    timings: dict[str, float],
    resolved_window,
) -> BatchBacktestResult | None:
    if context is None:
        return None
    cache = context.cache
    cached_signal = cache.get_signal(context.signal_key)
    if cached_signal is not None:
        store, buy_raw, sell_raw = _restore_signal_store(panel, cached_signal)
        return BatchBacktestResult(
            summaries=[],
            price_panel=panel,
            column_store=store,
            buy_raw=buy_raw,
            sell_raw=sell_raw,
            resolved_window=resolved_window,
            summary_df=None,
            stage_timings_sec=timings or None,
        )

    cached_features = cache.get_features(context.feature_key)
    if cached_features is None:
        return None
    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    feature_store = _restore_feature_store(panel, cached_features, owner="feature_cache")
    feature_names = feature_store.names
    signal_result = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=strategy,
        spec=spec,
        profile_timing=profile_timing,
        timings=timings,
        execution_cache=cache,
        node_cache_identity=context.node_cache_identity,
    ).execute_signal_stage(panel, feature_store)
    column_store, buy_raw, sell_raw = (
        signal_result.column_store,
        signal_result.buy_raw,
        signal_result.sell_raw,
    )
    cache.put_signal(
        context.signal_key,
        feature_names=feature_names,
        signal_names=column_store.names[len(feature_names) :],
        columns=dict(column_store.columns),
        buy_raw=buy_raw,
        sell_raw=sell_raw,
        row_count=panel.row_count,
    )
    return BatchBacktestResult(
        summaries=[],
        price_panel=panel,
        column_store=column_store,
        buy_raw=buy_raw,
        sell_raw=sell_raw,
        resolved_window=resolved_window,
        summary_df=None,
        stage_timings_sec=timings or None,
    )


def publish_execution_cache(
    context: ExecutionCacheContext | None,
    *,
    panel: PricePanel,
    column_store: ColumnStore,
    feature_names: tuple[str, ...],
    buy_raw: np.ndarray,
    sell_raw: np.ndarray,
) -> None:
    if context is None:
        return
    cache = context.cache
    cache.put_features(
        context.feature_key,
        {name: column_store.columns[name] for name in feature_names},
        row_count=panel.row_count,
    )
    cache.put_signal(
        context.signal_key,
        feature_names=feature_names,
        signal_names=column_store.names[len(feature_names) :],
        columns=dict(column_store.columns),
        buy_raw=buy_raw,
        sell_raw=sell_raw,
        row_count=panel.row_count,
    )


__all__ = [
    "ExecutionCacheContext",
    "build_node_cache_identity",
    "build_execution_cache_context",
    "publish_execution_cache",
    "restore_cached_batch",
]
