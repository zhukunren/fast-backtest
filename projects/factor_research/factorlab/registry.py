from __future__ import annotations

import json
from pathlib import Path

from config import get_config

from .schema import FactorRegistryEntry


class FactorRegistry:
    def __init__(self, path: str | Path, *, repo_root: Path | None = None) -> None:
        root = repo_root or get_config().paths.repo_root
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = (root / candidate).resolve()
        self.path = candidate.resolve()

    @classmethod
    def from_config(cls, *, cfg=None) -> "FactorRegistry":
        cfg = cfg or get_config()
        return cls(cfg.factors.registry_path, repo_root=cfg.paths.repo_root)

    def exists(self) -> bool:
        return self.path.exists()

    def ensure_parent(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, entry: FactorRegistryEntry) -> None:
        self.ensure_parent()
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(entry.to_dict(), ensure_ascii=False) + "\n")

    def load_entries(self, *, passed_only: bool | None = None) -> list[FactorRegistryEntry]:
        if not self.path.exists():
            return []

        entries: list[FactorRegistryEntry] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line:
                    continue
                raw = json.loads(line)
                entry = FactorRegistryEntry(
                    created_at=str(raw.get("created_at") or ""),
                    factor_ref=str(raw.get("factor_ref") or ""),
                    factor_name=str(raw.get("factor_name") or ""),
                    source_path=str(raw.get("source_path") or ""),
                    code_sha256=str(raw.get("code_sha256") or ""),
                    summary=dict(raw.get("summary") or {}),
                    passed_quality_gates=bool(raw.get("passed_quality_gates", False)),
                    failures=tuple(str(item) for item in (raw.get("failures") or ())),
                    artifacts={
                        str(key): str(value)
                        for key, value in dict(raw.get("artifacts") or {}).items()
                        if str(key).strip()
                    },
                )
                if passed_only is not None and bool(entry.passed_quality_gates) != bool(passed_only):
                    continue
                entries.append(entry)
        return entries

    def load_approved_factor_refs(self) -> list[str]:
        refs: list[str] = []
        seen: set[str] = set()
        for entry in self.load_entries(passed_only=True):
            factor_ref = str(entry.factor_ref).strip()
            if not factor_ref or factor_ref in seen:
                continue
            seen.add(factor_ref)
            refs.append(factor_ref)
        return refs
