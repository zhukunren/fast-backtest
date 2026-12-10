"""Compatibility imports for the Web strategy catalog."""

from web.domains.library.catalog import (
    get_library_catalog,
    get_library_catalog_summary,
    get_library_detail,
    invalidate_library_catalog_cache,
    list_library,
    read_library_detail_with_snapshot,
)

__all__ = [
    "get_library_catalog",
    "get_library_catalog_summary",
    "get_library_detail",
    "invalidate_library_catalog_cache",
    "list_library",
    "read_library_detail_with_snapshot",
]
