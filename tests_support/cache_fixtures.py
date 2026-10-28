"""Complete deterministic node identities for runtime ownership tests."""

from core.caching.plan_cache import NodeCacheKey


def make_node_key(operation: str) -> NodeCacheKey:
    return NodeCacheKey(
        strategy_identity={
            "owner": "fixture.strategy",
            "source_sha256": "source",
            "contract_hash": "contract",
            "plan_hash": "plan",
        },
        snapshot_identity={
            name: "fixture"
            for name in (
                "dataset_id",
                "content_sha256",
                "manifest_sha256",
                "semantic_fingerprint",
                "source_config_hash",
                "pit_identity",
                "sidecar_hash",
                "row_space_hash",
            )
        },
        row_space_identity="fixture",
        window={"start": "2025-01-01"},
        operation_id=operation,
        operation_version="1",
        parameter_digest="fixture",
        source_closure_sha256="fixture",
        upstream_key_digests=(),
        numeric_semantics={"dtype": "float64"},
        output_schema={"value": "float64"},
    )
