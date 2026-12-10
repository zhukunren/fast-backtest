"""SQLite write transactions for Web task stores."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager


@contextmanager
def task_write_transaction(connect: Callable[[], sqlite3.Connection]) -> Iterator[sqlite3.Connection]:
    """Acquire the writer lock before reading task state and release it on exit."""
    with closing(connect()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            yield connection
