import logging
import sqlite3
from pathlib import Path
from typing import Union

logger = logging.getLogger(__name__)

MEMORY = ":memory:"

# SQLite copies the -wal journal into the database every 1000 pages (about
# 4 MB) and then reuses the file without shrinking it, so it stays at 4 MB
# for as long as the app runs and is only removed on a clean close. Copy
# every 256 pages (about 1 MB with 4 KB pages) and cut the file back to
# 1 MB each time it is reused.
WAL_AUTOCHECKPOINT_PAGES = 256
WAL_SIZE_LIMIT_BYTES = 1024 * 1024

# files that together hold the history: the database and its WAL journal
DATABASE_FILE_SUFFIXES = ("", "-wal", "-shm")

BYTES_PER_KB = 1024
BYTES_PER_MB = 1024 * 1024
BYTES_PER_GB = 1024 * 1024 * 1024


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
        connection.execute(
            f"PRAGMA wal_autocheckpoint={int(WAL_AUTOCHECKPOINT_PAGES)}"
        )
        connection.execute(
            f"PRAGMA journal_size_limit={int(WAL_SIZE_LIMIT_BYTES)}"
        )
    connection.execute("PRAGMA synchronous=NORMAL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.create_function("casefold", 1, _casefold, deterministic=True)
    return connection


def checkpoint(connection: sqlite3.Connection) -> bool:
    """
    Copy everything from the -wal file into the database and empty the
    -wal file. Returns False when another connection (e.g. a database
    browser) kept SQLite from finishing.
    """
    busy, _wal_pages, _copied_pages = connection.execute(
        "PRAGMA wal_checkpoint(TRUNCATE)"
    ).fetchone()
    if busy:
        logger.warning(
            "Chat history: the history file is in use elsewhere, "
            "its journal could not be emptied"
        )
    return not busy


def storage_size_bytes(path: Union[str, Path]) -> int:
    """Bytes used on disk by the history database and its journal files."""
    total = 0
    for suffix in DATABASE_FILE_SUFFIXES:
        try:
            total += Path(f"{path}{suffix}").stat().st_size
        except OSError:
            # missing (e.g. -wal after a clean close) or not readable
            continue
    return total


def format_size(size_bytes: int) -> str:
    """Short human-readable size: '0 KB', '376 KB', '4.4 MB', '1.2 GB'."""
    if size_bytes >= BYTES_PER_GB:
        return f"{size_bytes / BYTES_PER_GB:.1f} GB"
    if size_bytes >= BYTES_PER_MB:
        return f"{size_bytes / BYTES_PER_MB:.1f} MB"
    if size_bytes <= 0:
        return "0 KB"
    # a tiny file still shows as 1 KB rather than 0
    return f"{max(1, round(size_bytes / BYTES_PER_KB))} KB"
