"""Environment checks for the public package."""

from __future__ import annotations

import importlib.metadata
import sys


def check() -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = [
        ("python", sys.version_info >= (3, 11), sys.version.split()[0]),
    ]
    for package in ("numpy", "pandas"):
        try:
            version = importlib.metadata.version(package)
            checks.append((f"dependency:{package}", True, version))
        except importlib.metadata.PackageNotFoundError:
            checks.append((f"dependency:{package}", False, "not installed"))
    return checks


def main() -> int:
    ok = True
    for name, passed, detail in check():
        status = "OK" if passed else "FAIL"
        print(f"[{status}] {name}: {detail}")
        ok = ok and passed
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
