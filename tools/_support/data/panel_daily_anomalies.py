"""Persist per-date market data anomalies during collection."""

from __future__ import annotations

import csv
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from tools._support.data.panel_daily_checkpoint import write_json
from tools._support.data.panel_daily_sources import inconsistent_ohlc_mask


class PanelDataWarnings:
    """Persist observed supplier anomalies without retaining all price rows."""

    columns = ("stock_code", "trade_date", "open", "high", "low", "close", "volume_lots", "issue")

    def __init__(self, output: Path):
        self.summary_path = output.with_suffix(".anomalies.json")
        self.csv_path = output.with_suffix(".anomalies.csv")
        self.lock = threading.Lock()
        self.seen_dates = set()
        self.summary = {
            "report_id": f"{os.getpid()}_{time.time_ns()}",
            "count": 0,
            "status": "running",
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        self._publish()
        with self.csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
            csv.DictWriter(stream, fieldnames=self.columns).writeheader()

    def _publish(self):
        self.summary["updated_at"] = datetime.now(timezone.utc).isoformat()
        write_json(self.summary_path, self.summary)

    def record(self, date, frame):
        if frame.empty:
            return
        with self.lock:
            if date in self.seen_dates:
                return
            bad = frame.loc[inconsistent_ohlc_mask(frame)].sort_values(["trade_date", "ts_code"], kind="mergesort")
            if not bad.empty:
                with self.csv_path.open("a", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=self.columns)
                    for row in bad.itertuples(index=False):
                        writer.writerow(
                            {
                                "stock_code": str(row.ts_code),
                                "trade_date": pd.Timestamp(str(row.trade_date)).strftime("%Y-%m-%d"),
                                **{name: float(getattr(row, name)) for name in ("open", "high", "low", "close")},
                                "volume_lots": float(row.vol),
                                "issue": "开盘或收盘价超出高低价范围" if row.high >= row.low else "最高价低于最低价",
                            }
                        )
                self.summary["count"] += len(bad)
                self._publish()
            self.seen_dates.add(date)

    def finish(self, status):
        with self.lock:
            self.summary["status"] = status
            self._publish()
