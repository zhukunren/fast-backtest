"""
急速回测系统 - 主入口
"""

from __future__ import annotations


def main() -> int:
    from app import run_application

    return run_application()


if __name__ == "__main__":
    raise SystemExit(main())
