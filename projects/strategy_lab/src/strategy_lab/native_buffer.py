"""Owned bounded compiler transport; spill records, never author/account state."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .identity import canonical, file_sha256


@dataclass
class SpoolRows(Sequence):
    path: str
    root: str
    table: str
    row_count: int
    sha256: str
    _stamp: tuple | None = field(default=None, repr=False)

    def validate(self, owner_root):
        path, root = Path(self.path).resolve(), Path(owner_root).resolve()
        if self.table not in {"candidates", "rejections"} or Path(self.root).resolve() != root or path.parent != root:
            raise ValueError("compiler spool is outside its owned directory")
        if file_sha256(path) != self.sha256:
            raise ValueError("compiler spool content changed")
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            if db.execute(f"SELECT COUNT(*) FROM {self.table}").fetchone()[0] != self.row_count:
                raise ValueError("compiler spool count differs")
        finally:
            db.close()
        stat = path.stat()
        self._stamp = (stat.st_size, stat.st_mtime_ns)

    def _open(self):
        if self._stamp is None:
            self.validate(self.root)
        stat = Path(self.path).stat()
        if self._stamp != (stat.st_size, stat.st_mtime_ns):
            raise ValueError("compiler spool changed after validation")
        db = sqlite3.connect(Path(self.path).as_uri() + "?mode=ro", uri=True)
        db.execute("PRAGMA cache_size=-2048")
        return db

    def __len__(self):
        return self.row_count

    def __iter__(self):
        db = self._open()
        try:
            for (payload,) in db.execute(f"SELECT payload FROM {self.table} ORDER BY seq"):
                yield json.loads(payload)
        finally:
            db.close()

    def __getitem__(self, index):
        if not isinstance(index, int):
            raise TypeError("compiler spool indexing requires an integer")
        if index < 0:
            index += self.row_count
        if not 0 <= index < self.row_count:
            raise IndexError(index)
        db = self._open()
        try:
            row = db.execute(f"SELECT payload FROM {self.table} WHERE seq=?", (index + 1,)).fetchone()
            if row is None:
                raise ValueError("compiler spool count differs")
            return json.loads(row[0])
        finally:
            db.close()


class ProposalBuffer:
    """Small proposals stay in memory; larger ones use a 2 MiB SQLite cache."""

    def __init__(self, root, memory_records=64, memory_bytes=1024**2):
        self.root = Path(root).resolve() if root is not None else None
        self.limit = memory_records
        self.byte_limit, self.memory_bytes = memory_bytes, 0
        self.candidates, self.rejections, self.seen = [], [], set()
        self.counts = {"candidates": 0, "rejections": 0}
        self.db = self.path = None

    def _spill(self):
        if self.root is None or not self.root.is_dir():
            raise ValueError("large compiler proposals require an owned spool directory")
        self.path = self.root / f"proposal_{uuid.uuid4().hex}.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA cache_size=-2048")
        self.db.execute("PRAGMA temp_store=FILE")
        self.db.execute("CREATE TABLE candidates(seq INTEGER PRIMARY KEY,candidate_id TEXT UNIQUE,payload TEXT)")
        self.db.execute("CREATE TABLE rejections(seq INTEGER PRIMARY KEY,payload TEXT)")
        for seq, row in enumerate(self.candidates, 1):
            self.db.execute("INSERT INTO candidates VALUES (?,?,?)", (seq, row["candidate_id"], canonical(row)))
        for seq, row in enumerate(self.rejections, 1):
            self.db.execute("INSERT INTO rejections VALUES (?,?)", (seq, canonical(row)))
        self.candidates.clear()
        self.rejections.clear()
        self.seen.clear()

    def add_candidate(self, row):
        if self.db is None:
            if row["candidate_id"] in self.seen:
                return False
            self.seen.add(row["candidate_id"])
            self.candidates.append(row)
            self.memory_bytes += len(canonical(row).encode("utf-8"))
        else:
            result = self.db.execute(
                "INSERT OR IGNORE INTO candidates VALUES (?,?,?)",
                (self.counts["candidates"] + 1, row["candidate_id"], canonical(row)),
            )
            if not result.rowcount:
                return False
        self.counts["candidates"] += 1
        self._bound()
        return True

    def add_rejection(self, row):
        self.counts["rejections"] += 1
        if self.db is None:
            self.rejections.append(row)
            self.memory_bytes += len(canonical(row).encode("utf-8"))
        else:
            self.db.execute("INSERT INTO rejections VALUES (?,?)", (self.counts["rejections"], canonical(row)))
        self._bound()

    def _bound(self):
        if self.db is None and (sum(self.counts.values()) > self.limit or self.memory_bytes > self.byte_limit):
            self._spill()

    def finish(self):
        if self.db is None:
            return self.candidates, self.rejections
        self.db.commit()
        self.db.close()
        self.db = None
        sha = file_sha256(self.path)
        return tuple(
            SpoolRows(str(self.path), str(self.root), table, self.counts[table], sha)
            for table in ("candidates", "rejections")
        )

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None
