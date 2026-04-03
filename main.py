"""
急速回测系统 - 主入口
"""

from __future__ import annotations

from collections.abc import Callable


def _load_run_application() -> Callable[[], None]:
    from app import run_application

    return run_application


def main() -> None:
    _load_run_application()()


if __name__ == "__main__":
    main()


