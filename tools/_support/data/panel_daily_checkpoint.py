"""Per-interface, per-query checkpoints scoped to a parent bundle and protocol."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from core.exceptions import DataValidationError
from core.research_identity import sha256_file, stable_hash
from core.runtime.output import write_json_atomic
from tools._support.data.panel_online_io import atomic_write_frame


def write_json(path: Path, payload: dict) -> None:
    for attempt in range(6):
        try:
            write_json_atomic(path, payload)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in {None, 5, 32, 33} or attempt == 5:
                raise
            time.sleep(min(0.02 * 2**attempt, 0.2))


class QueryCheckpoint:
    def __init__(self, root: Path, *, protocol: dict):
        self.protocol = protocol
        self.protocol_id = stable_hash(protocol)
        self.root = root / self.protocol_id
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / "protocol.json"
        if path.exists() and json.loads(path.read_text(encoding="utf-8")) != protocol:
            raise DataValidationError("checkpoint parent/field protocol mismatch")
        write_json(path, protocol)

    def paths(self, endpoint: str, query: dict) -> tuple[Path, Path]:
        key = stable_hash({"endpoint": endpoint, "query": query})
        return self.root / endpoint / f"{key}.parquet", self.root / endpoint / f"{key}.json"

    def load(self, endpoint: str, query: dict) -> tuple[pd.DataFrame, dict] | None:
        requested_date = str(query.get("trade_date") or "")
        if requested_date and requested_date >= datetime.now().strftime("%Y%m%d"):
            return None
        data, meta = self.paths(endpoint, query)
        if not meta.is_file():
            return None
        record = json.loads(meta.read_text(encoding="utf-8"))
        if record.get("protocol_id") != self.protocol_id or record.get("query") != query:
            raise DataValidationError("checkpoint identity mismatch")
        if record.get("request_status") != "complete":
            return None
        if not data.is_file() or record.get("file_sha256") != sha256_file(data):
            raise DataValidationError("checkpoint content hash mismatch")
        frame = pd.read_parquet(data)
        if len(frame) != record.get("rows") or list(frame.columns) != record.get("columns"):
            raise DataValidationError("checkpoint schema/row count mismatch")
        if requested_date and "trade_date" in record.get("fields", ()):
            dates = pd.to_datetime(frame["trade_date"], format="mixed", errors="coerce").dt.strftime("%Y%m%d")
            if dates.isna().any() or not dates.eq(requested_date).all():
                raise DataValidationError("checkpoint contains out-of-range trade dates")
        return frame, record

    def save(self, endpoint: str, query: dict, frame: pd.DataFrame, record: dict) -> dict:
        data, meta = self.paths(endpoint, query)
        atomic_write_frame(frame, data, dry_run=False)
        stored = {
            **record,
            "query": query,
            "protocol_id": self.protocol_id,
            "columns": list(frame.columns),
            "rows": len(frame),
            "file_sha256": sha256_file(data),
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        write_json(meta, stored)
        return stored

    def failure(self, endpoint: str, query: dict, *, status: str, message: str) -> None:
        _, meta = self.paths(endpoint, query)
        write_json(
            meta,
            {
                "endpoint": endpoint,
                "query": query,
                "protocol_id": self.protocol_id,
                "request_status": status,
                "message": message,
                "completed_at_utc": datetime.now(timezone.utc).isoformat(),
            },
        )
