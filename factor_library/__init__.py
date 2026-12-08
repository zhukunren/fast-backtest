"""Candidate factor authoring library; not part of the production V1 loader."""

from pathlib import Path as _Path

_project_library = _Path(__file__).resolve().parents[1] / "projects/factor_research/src/factor_library"
if _project_library.is_dir():
    __path__.append(str(_project_library))
