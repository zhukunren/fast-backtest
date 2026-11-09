"""Atomic, validated daily download checkpoints for the online updater."""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from core.research_identity import sha256_file
from tools._support.panel_online_io import atomic_write_frame


class DailyFrameCache:
    def __init__(self, output: Path, *, columns: list[str], fields: str):
        self.columns = columns
        self.fields = fields
        signature = json.dumps({"columns": columns, "fields": fields}, sort_keys=True).encode()
        self.directory = output.parent / f".{output.name}.daily-staging" / hashlib.sha256(signature).hexdigest()[:16]

    def _paths(self, date: str) -> tuple[Path, Path]:
        datetime.strptime(date, "%Y%m%d")
        return self.directory / f"{date}.parquet", self.directory / f"{date}.json"

    def load(self, date: str) -> pd.DataFrame | None:
        if date >= datetime.now().strftime("%Y%m%d"):
            return None
        data_path, metadata_path = self._paths(date)
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            if (
                metadata.get("trade_date") != date
                or metadata.get("fields") != self.fields
                or metadata.get("columns") != self.columns
                or metadata.get("file_sha256") != sha256_file(data_path)
            ):
                return None
            frame = pd.read_parquet(data_path)
            if frame.empty or list(frame.columns) != self.columns or len(frame) != metadata.get("rows"):
                return None
            dates = pd.to_datetime(frame["trade_date"].astype(str), format="mixed", errors="coerce")
            return frame if dates.dt.strftime("%Y%m%d").eq(date).all() else None
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            return None

    def save(self, date: str, frame: pd.DataFrame) -> None:
        data_path, metadata_path = self._paths(date)
        atomic_write_frame(frame, data_path, dry_run=False)
        metadata = {
            "trade_date": date,
            "columns": self.columns,
            "fields": self.fields,
            "rows": len(frame),
            "file_sha256": sha256_file(data_path),
        }
        temporary = metadata_path.with_name(f".{metadata_path.name}.{os.getpid()}-{time.time_ns()}.tmp")
        try:
            temporary.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, metadata_path)
        finally:
            temporary.unlink(missing_ok=True)

    def read_dates(self, dates: list[str]) -> pd.DataFrame:
        frames = []
        for date in sorted(dates):
            frame = pd.read_parquet(self._paths(date)[0])
            if not frame.empty:
                frames.append(frame)
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=self.columns)

    def cleanup(self, dates: list[str]) -> None:
        for date in sorted(dates):
            for path in self._paths(date):
                path.unlink(missing_ok=True)
        try:
            self.directory.rmdir()
            self.directory.parent.rmdir()
        except OSError:
            pass
