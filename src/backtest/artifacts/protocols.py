"""Artifact generation protocol constants.

Defines the generation protocol version, release identifiers, generation rules,
and media types used in artifact catalog construction and validation.
"""

__all__ = [
    "GENERATION_PROTOCOL_VERSION",
    "RELEASE_ID",
    "GENERATION_RULE_IMMUTABLE_COPY",
    "GENERATION_RULE_EXTERNAL_APPEND_ONLY",
    "MEDIA_TYPE_CSV",
    "MEDIA_TYPE_JSON",
    "MEDIA_TYPE_JSONL",
    "MEDIA_TYPE_JSON_JSONL",
    "MEDIA_TYPE_TEXT",
]

# Protocol versioning
GENERATION_PROTOCOL_VERSION = 1
RELEASE_ID = "v1-schema-v2"

# Generation rules
GENERATION_RULE_IMMUTABLE_COPY = "immutable_copy"
GENERATION_RULE_EXTERNAL_APPEND_ONLY = "external_append_only"

# Media types
MEDIA_TYPE_CSV = "CSV"
MEDIA_TYPE_JSON = "JSON"
MEDIA_TYPE_JSONL = "JSONL"
MEDIA_TYPE_JSON_JSONL = "JSON/JSONL"
MEDIA_TYPE_TEXT = "TEXT"
