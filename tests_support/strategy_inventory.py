"""Expected checked-in Web owners from the production deployment manifest."""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath


def deployed_web_strategy_names(root: Path) -> set[str]:
    payload = json.loads((root / "config" / "strategy-deployment.json").read_text(encoding="utf-8"))
    return {
        path.parent.name
        for entry in payload["trusted_sources"]
        if (path := PurePosixPath(entry["path"])).parts[:2] == ("web", "strategy_library")
        and path.name == "strategy.py"
    }
