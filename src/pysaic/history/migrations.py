"""
Schema versions of the history database.

The version lives in SQLite's own `PRAGMA user_version`. To change the
schema, add a function to MIGRATIONS under the next number and raise
TARGET_VERSION; existing files are backed up before they are upgraded.
"""

import logging
import sqlite3
from pathlib import Path
from typing import Callable, Optional

from pysaic.history.db import open_connection

logger = logging.getLogger(__name__)

TARGET_VERSION = 2


def _create_v1(connection: sqlite3.Connection):
    connection.execute(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            server TEXT NOT NULL,
            nick TEXT NOT NULL,
            username TEXT NOT NULL,
            host TEXT NOT NULL,
            hits INTEGER NOT NULL DEFAULT 1,
            first_seen INTEGER NOT NULL,
            last_seen INTEGER NOT NULL,
            UNIQUE (server, nick, username, host)
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp INTEGER NOT NULL,
            server TEXT NOT NULL,
            channel TEXT NOT NULL,
            user_id INTEGER REFERENCES users (id) ON DELETE SET NULL,
            faction TEXT,
            msg_type TEXT NOT NULL,
            content TEXT NOT NULL,
            display_name TEXT,
            hidden INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    connection.execute(
        "CREATE INDEX idx_users_server_nick ON users (server, nick)"
    )
    connection.execute(
        "CREATE INDEX idx_messages_channel_time "
        "ON messages (server, channel, timestamp DESC)"
    )
    connection.execute(
        "CREATE INDEX idx_messages_user_time "
        "ON messages (user_id, timestamp DESC)"
    )
    connection.execute(
        "CREATE INDEX idx_messages_faction ON messages (faction)"
    )


def _add_author_standing_v2(connection: sqlite3.Connection):
    """Rank and reputation the author had when they sent the message."""
    connection.execute("ALTER TABLE messages ADD COLUMN rank TEXT")
    connection.execute("ALTER TABLE messages ADD COLUMN reputation TEXT")


# version -> step that upgrades the previous version to it
MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {
    1: _create_v1,
    2: _add_author_standing_v2,
}


class NewerDatabaseError(Exception):
    """The file was written by a newer PySAIC; we must not touch it."""


def get_version(connection: sqlite3.Connection) -> int:
    return connection.execute("PRAGMA user_version").fetchone()[0]


def _run_step(connection: sqlite3.Connection, version: int):
    connection.execute("BEGIN")
    try:
        MIGRATIONS[version](connection)
        # user_version is part of the file header, so it commits (or rolls
        # back) together with the step
        connection.execute(f"PRAGMA user_version = {int(version)}")
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise


def backup_path(path: Path, version: int) -> Path:
    return path.with_name(f"{path.name}.v{version}.bak")


def delete_backups(path: Path):
    for backup in path.parent.glob(f"{path.name}.v*.bak"):
        logger.info("Deleting old chat history copy %s", backup)
        backup.unlink(missing_ok=True)


def _backup(connection: sqlite3.Connection, path: Path, version: int):
    target = backup_path(path, version)
    logger.info("Backing up chat history v%s to %s", version, target)
    destination = sqlite3.connect(str(target))
    try:
        # Connection.backup reads a consistent copy, WAL included
        connection.backup(destination)
    finally:
        destination.close()


def migrate(
    connection: sqlite3.Connection,
    path: Optional[Path] = None,
    target_version: int = TARGET_VERSION,
):
    """
    Bring the database to target_version. Raises NewerDatabaseError if the
    file is already newer (the caller then works without it).
    """
    version = get_version(connection)
    if version > target_version:
        raise NewerDatabaseError(
            f"chat history is version {version}, "
            f"this PySAIC knows up to {target_version}"
        )
    if version == target_version:
        return

    if version > 0 and path is not None:
        _backup(connection, path, version)

    for step in range(version + 1, target_version + 1):
        logger.info("Upgrading chat history to version %s", step)
        _run_step(connection, step)


def open_and_migrate(path: Path) -> tuple[sqlite3.Connection, Optional[str]]:
    """
    Open the history file and upgrade it. If the file can't be used (newer
    version, broken file), return an in-memory database instead and the
    reason, so the app keeps working and the file stays untouched.
    """
    try:
        connection = open_connection(path)
    except sqlite3.Error as error:
        logger.exception("Could not open chat history %s", path)
        return _memory_database(), f"could not open the history file ({error})"

    try:
        migrate(connection, path)
    except NewerDatabaseError as error:
        logger.warning("%s; history is not saved this session", error)
        connection.close()
        return _memory_database(), "it was saved by a newer PySAIC version"
    except sqlite3.Error as error:
        logger.exception("Could not upgrade chat history %s", path)
        connection.close()
        return _memory_database(), f"the history file is damaged ({error})"
    return connection, None


def _memory_database() -> sqlite3.Connection:
    connection = open_connection(":memory:")
    migrate(connection)
    return connection
