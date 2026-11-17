"""Observed output fingerprints and bounded-memory diversity aggregation."""

from __future__ import annotations

import hashlib
import sqlite3
from collections import Counter

from .identity import canonical

_ADMINISTRATIVE_IDS = {
    "order_id",
    "fill_id",
    "trade_id",
    "risk_order_id",
    "parent_order_id",
    "client_order_id",
    "decision_id",
    "run_id",
    "task_id",
    "strategy_id",
}


def frame_fingerprint(frame, *, drop_ids=False):
    if frame is None:
        return None
    import pandas as pd

    columns = [name for name in frame.columns if not drop_ids or str(name) not in _ADMINISTRATIVE_IDS]
    projected = frame.loc[:, columns]
    result = hashlib.sha256(canonical([(str(name), str(projected[name].dtype)) for name in columns]).encode())
    rows = pd.util.hash_pandas_object(projected, index=False).to_numpy()
    result.update(memoryview(rows).cast("B"))
    return result.hexdigest()


def execution_evidence(payload):
    execution = payload.execution
    fills = getattr(execution, "fills_df", None)
    risk_fills = getattr(execution, "risk_fills_df", None)
    fill_fingerprint = None
    if fills is not None:
        from .identity import digest

        fill_fingerprint = digest(
            {
                "fills": frame_fingerprint(fills, drop_ids=True),
                "risk_fills": frame_fingerprint(risk_fills, drop_ids=True),
            }
        )
    return {
        "equity_fingerprint": frame_fingerprint(payload.equity_curve),
        "fill_fingerprint": fill_fingerprint,
        "no_fills": bool(fills.empty and (risk_fills is None or risk_fills.empty)) if fills is not None else None,
        "execution_fingerprint_scope": "materialized equity path and, when available, fill rows excluding administrative IDs; stock/slot identity retained; no cross-period equivalence claim",
    }


class Diversity:
    """SQLite temporary file bounds aggregation memory independently of row count."""

    def __init__(self):
        self.db = sqlite3.connect("")
        self.db.execute("PRAGMA cache_size=-2048")
        self.db.execute("CREATE TABLE seen(kind TEXT, value TEXT, PRIMARY KEY(kind,value)) WITHOUT ROWID")
        self.counts = Counter()
        self.rows = 0

    def add(self, evidence):
        evidence = evidence if isinstance(evidence, dict) else {}
        context = evidence.get("behavior_context")
        for kind, key in (
            ("logic", "logic_id"),
            ("raw_signal", "signal_fingerprint"),
            ("equity_path", "equity_fingerprint"),
            ("fill_path", "fill_fingerprint"),
        ):
            value = evidence.get(key)
            if kind == "logic" and evidence.get("count_unit") not in {
                "normalized_logic_structures",
                "source_backed_native_assemblies",
            }:
                value = None
            scope = evidence.get("source_owner") if kind == "logic" else context
            if scope is None:
                value = None
            if value:
                self.db.execute("INSERT OR IGNORE INTO seen VALUES (?,?)", (kind, canonical([scope, value])))
            else:
                self.counts[f"rows_without_{kind}_evidence"] += 1
        self.counts["rows_without_buy_intent"] += evidence.get("buy_intent_rows") == 0
        self.counts["rows_without_fills"] += evidence.get("no_fills") is True
        self.rows += 1
        if self.rows % 1000 == 0:
            self.db.commit()

    def report(self):
        counts = dict(self.db.execute("SELECT kind,COUNT(*) FROM seen GROUP BY kind"))
        return {
            "observed_rows": self.rows,
            **{
                f"distinct_{kind}_count": counts.get(kind, 0)
                for kind in ("logic", "raw_signal", "equity_path", "fill_path")
            },
            **{
                f"rows_without_{kind}_evidence": self.counts[f"rows_without_{kind}_evidence"]
                for kind in ("logic", "raw_signal", "equity_path", "fill_path")
            },
            "rows_without_buy_intent": self.counts["rows_without_buy_intent"],
            "rows_without_fills": self.counts["rows_without_fills"],
            "scope": "observed completed/no_signal rows; structures are source-scoped, outputs are input/config-scoped; unknown evidence stays unknown",
        }

    def close(self):
        self.db.close()
