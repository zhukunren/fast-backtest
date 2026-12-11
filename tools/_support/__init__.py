"""Private implementations used by the tool command entrypoints."""

from __future__ import annotations

import sys
from pathlib import Path


def bootstrap_checkout() -> None:
    """Resolve packages from this source checkout before editable or installed copies."""
    root = Path(__file__).resolve().parents[2]
    source = root / "src"
    if not (source / "core" / "__init__.py").is_file():
        return

    # Make core available to resolve the rest of the checkout.
    sys.path.insert(0, str(source))
    from core import use_checkout_import_roots

    use_checkout_import_roots(root)
