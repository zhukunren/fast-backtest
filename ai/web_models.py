"""
Web job runtime data models.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class JobRecord:
    job_id: str
    user_id: str
    kind: str
    status: str
    created_at: datetime
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    progress: dict = field(default_factory=dict)
    error: Optional[str] = None
    files: dict = field(default_factory=dict)
    log_tail: deque = field(default_factory=lambda: deque(maxlen=200))
    output_dir: Optional[Path] = None
    result_payload: Optional[dict] = None


__all__ = [
    "JobRecord",
]
