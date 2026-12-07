import sqlite3

import pytest

from pysaic.history.db import (
    WAL_AUTOCHECKPOINT_PAGES,
    WAL_SIZE_LIMIT_BYTES,
    checkpoint,
    format_size,
    open_connection,
    storage_size_bytes,
)
from pysaic.history.service import ChatHistory
from pysaic.history.types import MessageType

SERVER = "irc.example.org"


def wal_path(database_path):
    return database_path.with_name(database_path.name + "-wal")


def fill(history: ChatHistory, count: int = 3000):
    for number in range(count):
        history.record("#chat", MessageType.chat, f"message {number} " * 20)


@pytest.mark.parametrize(
    "size_bytes, expected",
    [
        (0, "0 KB"),
        (-5, "0 KB"),
        (100, "1 KB"),
        (376 * 1024, "376 KB"),
        (1024 * 1024 - 1, "1024 KB"),
        (1024 * 1024, "1.0 MB"),
        (4052 * 1024 + 32 * 1024 + 376 * 1024, "4.4 MB"),
        (3 * 1024 * 1024 * 1024, "3.0 GB"),
    ],
)
def test_format_size(size_bytes, expected):
    assert format_size(size_bytes) == expected


def test_storage_size_counts_database_and_journal_files(tmp_path):
    database_path = tmp_path / "history.db"
    assert storage_size_bytes(database_path) == 0
    database_path.write_bytes(b"x" * 100)
    wal_path(database_path).write_bytes(b"x" * 20)
    database_path.with_name("history.db-shm").write_bytes(b"x" * 3)
    # other files next to it are not part of the history
    database_path.with_name("history.db.v1.bak").write_bytes(b"x" * 1000)
    assert storage_size_bytes(database_path) == 123


def test_wal_limits_are_set(tmp_path):
    connection = open_connection(tmp_path / "history.db")
    try:
        limit = connection.execute("PRAGMA journal_size_limit").fetchone()[0]
        pages = connection.execute("PRAGMA wal_autocheckpoint").fetchone()[0]
    finally:
        connection.close()
    assert limit == WAL_SIZE_LIMIT_BYTES
    assert pages == WAL_AUTOCHECKPOINT_PAGES


def test_checkpoint_empties_wal_file(tmp_path):
    database_path = tmp_path / "history.db"
    history = ChatHistory.open(database_path, SERVER)
    try:
        fill(history, 300)
        assert wal_path(database_path).stat().st_size > 0
        assert history.compact() is True
        assert wal_path(database_path).stat().st_size == 0
    finally:
        history.close()


def test_wal_shrinks_back_to_limit_while_running(tmp_path):
    database_path = tmp_path / "history.db"
    history = ChatHistory.open(database_path, SERVER)
    try:
        # several MB of messages: SQLite's own checkpoints keep the
        # journal near 1 MB instead of letting it grow to 4 MB
        for _batch in range(20):
            fill(history, 300)
            assert wal_path(database_path).stat().st_size <= (
                WAL_SIZE_LIMIT_BYTES + 64 * 1024
            )
        assert database_path.stat().st_size > WAL_SIZE_LIMIT_BYTES
    finally:
        history.close()


def test_close_removes_wal_file(tmp_path):
    database_path = tmp_path / "history.db"
    history = ChatHistory.open(database_path, SERVER)
    fill(history, 300)
    history.close()
    assert not wal_path(database_path).exists()
    reopened = ChatHistory.open(database_path, SERVER)
    try:
        assert len(reopened.recent("#chat", 1000)) == 300
    finally:
        reopened.close()


def test_compact_folds_in_journal_left_by_killed_session(tmp_path):
    database_path = tmp_path / "history.db"
    history = ChatHistory.open(database_path, SERVER)
    fill(history, 300)
    # a second connection keeps the journal alive, like a killed app
    left_open = sqlite3.connect(str(database_path))
    left_open.execute("SELECT 1 FROM messages LIMIT 1").fetchall()
    history.connection.close()
    left_open.close()
    database_path_size = database_path.stat().st_size

    reopened = ChatHistory.open(database_path, SERVER)
    try:
        assert reopened.compact() is True
        assert len(reopened.recent("#chat", 1000)) == 300
        assert database_path.stat().st_size >= database_path_size
    finally:
        reopened.close()


def test_checkpoint_reports_busy_database(tmp_path):
    database_path = tmp_path / "history.db"
    history = ChatHistory.open(database_path, SERVER)
    reader = open_connection(database_path)
    try:
        fill(history, 50)
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM messages").fetchone()
        fill(history, 50)
        assert checkpoint(history.connection) is False
    finally:
        reader.execute("ROLLBACK")
        reader.close()
        history.close()


def test_storage_size_of_history(tmp_path):
    database_path = tmp_path / "history.db"
    history = ChatHistory.open(database_path, SERVER)
    try:
        fill(history, 100)
        assert history.storage_size() == storage_size_bytes(database_path)
        assert history.storage_size() > 0
    finally:
        history.close()
    assert ChatHistory().storage_size() == 0


def test_clear_shrinks_storage(tmp_path):
    database_path = tmp_path / "history.db"
    history = ChatHistory.open(database_path, SERVER)
    try:
        fill(history, 2000)
        before = history.storage_size()
        assert history.clear() is True
        assert history.storage_size() < before / 4
        assert wal_path(database_path).stat().st_size == 0
    finally:
        history.close()
