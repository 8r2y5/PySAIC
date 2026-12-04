import logging
import sqlite3
from pathlib import Path
from typing import Union

logger = logging.getLogger(__name__)

MEMORY = ":memory:"


def _casefold(value):
    # SQLite's own LOWER() only knows ASCII, so Cyrillic and other letters
    # would not match case-insensitively.
    if value is None:
        return None
    return str(value).casefold()


def open_connection(path: Union[str, Path]) -> sqlite3.Connection:
    """
    Open the history database. Autocommit mode: every statement is its own
    transaction unless a migration opens one with BEGIN.
    """
    connection = sqlite3.connect(
        str(path), isolation_level=None, check_same_thread=False
    )
    connection.row_factory = sqlite3.Row
    if str(path) != MEMORY:
        # WAL lets reads run while a write is in progress
        connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=NORMAL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.create_function("casefold", 1, _casefold, deterministic=True)
    return connection
