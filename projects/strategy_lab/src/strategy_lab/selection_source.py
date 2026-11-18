"""Bounded, read-only retained-ID view over a validated selection snapshot."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Set
from types import MappingProxyType


class SelectionSource(Set[str]):
    """Own the read transaction until import/recovery completes; never copy N IDs."""

    def __init__(self, connection: sqlite3.Connection, manifest: dict, count: int):
        self._db = connection
        self._count = count
        self._closed = False
        self.binding = MappingProxyType(
            {
                "schema": "selection-snapshot-v1",
                "identity": manifest["identity"],
                "content_digest": manifest["selection_digest"],
                "count": count,
            }
        )

    def _require_open(self):
        if self._closed:
            raise RuntimeError("selection snapshot is closed")

    def __len__(self) -> int:
        self._require_open()
        return self._count

    def __contains__(self, candidate_id: object) -> bool:
        self._require_open()
        return (
            isinstance(candidate_id, str)
            and self._db.execute("SELECT 1 FROM selection WHERE candidate_id=? AND keep=1", (candidate_id,)).fetchone()
            is not None
        )

    def __iter__(self) -> Iterator[str]:
        self._require_open()
        cursor = self._db.execute("SELECT candidate_id FROM selection WHERE keep=1 ORDER BY seq")
        try:
            for row in cursor:
                yield row[0]
        finally:
            cursor.close()

    def close(self):
        if not self._closed:
            self._closed = True
            self._db.close()

    def __enter__(self):
        self._require_open()
        return self

    def __exit__(self, *_):
        self.close()
