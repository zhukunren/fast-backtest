from __future__ import annotations

from pathlib import Path

from strategies.layout import get_family_root


_PACKAGE_DIR = Path(__file__).resolve().parent
_CATALOG_DIR = get_family_root("builtin")

# Keep the compatibility package path visible for static tooling while still
# resolving real strategy modules from strategies/catalog/builtin.
__path__ = [str(_PACKAGE_DIR), str(_CATALOG_DIR)]
