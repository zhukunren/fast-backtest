"""
急速回测系统 - 主入口
"""

from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent
    source = root / "src"
    if (source / "core" / "__init__.py").is_file():
        sys.path.insert(0, str(source))
        from core import use_checkout_import_roots

        use_checkout_import_roots(root)

    from app import run_application

    return run_application()


if __name__ == "__main__":
    raise SystemExit(main())
