"""Complete input identity for production panel node caching."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from typing import TypedDict

import numpy as np
import pandas as pd

from backtest.panel_native import PricePanel


class _NodeCacheIdentity(TypedDict):
    snapshot_identity: dict[str, object]
    row_space_identity: str
    window: dict[str, str]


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
    return panel.index.identity_hash


def _node_cache_identity_from_snapshot(
    identity: Mapping[str, object], *, panel: PricePanel, start_date: str, end_date: str, sidecar_hash: str
) -> _NodeCacheIdentity | None:
    from core.research_identity import stable_hash

    row_space_hash = _row_space_hash(panel)
    content_sha256 = str(identity.get("content_sha256") or identity.get("declared_content_sha256") or "").strip()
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
        "window": {"start_date": str(start_date), "end_date": str(end_date)},
    }


def build_node_cache_identity(
    ctx, *, panel: PricePanel, start_date: str, end_date: str, sidecar_payload=None
) -> _NodeCacheIdentity | None:
    """Identify immutable panel content, row layout, universe, sidecars and window."""

    cache = getattr(ctx, "execution_cache", None)
    if cache is None or not callable(getattr(cache, "get_or_compute_node", None)):
        return None

    from core.caching.source_node_cache import BoundSourceNodeCache
    from core.panel.identity import immutable_panel_data_identity, panel_data_identity
    from core.research_identity import stable_hash

    source_bound = type(cache) is BoundSourceNodeCache
    try:
        identity = (
            panel_data_identity(ctx.cfg, verify_content=False)
            if source_bound
            else immutable_panel_data_identity(ctx.cfg)
        )
    except Exception:
        return None
    if identity is None or identity.get("manifest_consistent") is not True:
        return None
    if identity.get("immutable_snapshot") is not True:
        # A trusted source-scoped binding fingerprints the actual arrays on
        # every lookup (memoized only for fully sealed storage). This is an
        # explicit content-verified mode, not an immutable-snapshot assertion.
        if not source_bound:
            return None
        identity = {**identity, "cache_input_mode": "actual_input_fingerprints_v1"}
    sidecar_hash = stable_hash(
        {
            "stock_industry_map": (
                sorted(sidecar_payload.items(), key=lambda item: str(item[0]).casefold())
                if isinstance(sidecar_payload, dict)
                else None
            ),
            "universe_resolution": _cache_payload(getattr(ctx, "universe_resolution", None)),
            "exclude_st": bool(getattr(getattr(ctx.cfg, "backtest", None), "exclude_st", False)),
            "price_adjustment": getattr(getattr(ctx.cfg, "panel", None), "price_adjustment", "none"),
        }
    )
    built = _node_cache_identity_from_snapshot(
        identity, panel=panel, start_date=start_date, end_date=end_date, sidecar_hash=sidecar_hash
    )
    if built is not None and identity.get("cache_input_mode"):
        built["snapshot_identity"]["cache_input_mode"] = identity["cache_input_mode"]
    return built


__all__ = ["build_node_cache_identity"]
