from __future__ import annotations

from config import get_config
from .backtest_session_service import BacktestSessionService


class BacktestApplication:
    """
    Thin application layer for startup lifecycle:
    config -> validation -> strategy load -> backtest -> summary/metadata.
    """

    def __init__(self) -> None:
        self.session = BacktestSessionService()

    def run(self) -> None:
        cfg = get_config()
        self.session.run(cfg, raw_print=print, print_summary=True)


def run_application() -> None:
    BacktestApplication().run()
