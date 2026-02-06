from __future__ import annotations

import re

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_strategy_name(name: str, *, default: str = "ai_strategy") -> str:
    """
    Normalize a user-provided name to a safe filename component.
    - Removes path separators and disallowed characters.
    - Avoids empty/relative names like "." or "..".
    """
    raw = str(name or "").strip()
    if not raw:
        return default
    cleaned = raw.replace("\\", "_").replace("/", "_")
    cleaned = _SAFE_NAME_RE.sub("_", cleaned).strip("._-")
    if not cleaned or cleaned in {".", ".."}:
        return default
    if len(cleaned) > 80:
        cleaned = cleaned[:80]
    return cleaned
