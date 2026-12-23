import sqlite3

import pytest

from pysaic.history import migrations
from pysaic.history.db import open_connection
from pysaic.history.migrations import (
    TARGET_VERSION,
    NewerDatabaseError,
    backup_path,
    get_version,
    migrate,
    open_and_migrate,
)
from pysaic.history.service import ChatHistory


def _tables(connection):
    return {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }


def test_new_file_gets_current_schema_and_settings(tmp_path):
    path = tmp_path / "history.db"
    connection, reason = open_and_migrate(path)

    assert reason is None
    assert get_version(connection) == TARGET_VERSION
    assert {"users", "messages"} <= _tables(connection)
    assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    # NORMAL == 1
    assert connection.execute("PRAGMA synchronous").fetchone()[0] == 1
    connection.close()
    assert path.exists()


def test_reopening_current_version_changes_nothing(tmp_path):
    path = tmp_path / "history.db"
    connection, _ = open_and_migrate(path)
    connection.execute(
        "INSERT INTO messages (timestamp, server, channel, msg_type, content)"
        " VALUES (1, 's', '#c', 'chat', 'hello')"
    )
    connection.close()

    connection, reason = open_and_migrate(path)
    assert reason is None
    assert connection.execute("SELECT content FROM messages").fetchone()[
        0
    ] == ("hello")
    assert not list(tmp_path.glob("*.bak"))
    connection.close()


def test_newer_file_is_left_alone_and_memory_is_used(tmp_path):
    path = tmp_path / "history.db"
    connection, _ = open_and_migrate(path)
    connection.execute("PRAGMA user_version = 99")
    connection.close()

    connection, reason = open_and_migrate(path)

    assert "newer" in reason
    assert get_version(connection) == TARGET_VERSION
    assert connection.execute("PRAGMA database_list").fetchone()[2] == ""
    connection.close()
    check = sqlite3.connect(path)
    assert check.execute("PRAGMA user_version").fetchone()[0] == 99
    check.close()


def test_migrate_raises_for_newer_version():
    connection = open_connection(":memory:")
    connection.execute("PRAGMA user_version = 5")
    with pytest.raises(NewerDatabaseError):
        migrate(connection)


def test_upgrade_backs_up_and_runs_each_step(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    connection, _ = open_and_migrate(path)
    connection.execute(
        "INSERT INTO messages (timestamp, server, channel, msg_type, content)"
        " VALUES (1, 's', '#c', 'chat', 'kept')"
    )

    def next_step(conn):
        conn.execute("ALTER TABLE messages ADD COLUMN extra TEXT")

    def step_after(conn):
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY)")

    newest = TARGET_VERSION + 2
    monkeypatch.setitem(migrations.MIGRATIONS, newest - 1, next_step)
    monkeypatch.setitem(migrations.MIGRATIONS, newest, step_after)
    migrate(connection, path, target_version=newest)

    assert get_version(connection) == newest
    assert "notes" in _tables(connection)
    backup = backup_path(path, TARGET_VERSION)
    assert backup.name == f"history.db.v{TARGET_VERSION}.bak"
    copy = sqlite3.connect(backup)
    version = copy.execute("PRAGMA user_version").fetchone()[0]
    assert version == TARGET_VERSION
    assert copy.execute("SELECT content FROM messages").fetchone()[0] == "kept"
    copy.close()
    connection.close()


def test_v1_history_keeps_its_messages_and_clear_deletes_the_copy(tmp_path):
    path = tmp_path / "history.db"
    connection = open_connection(path)
    migrate(connection, target_version=1)
    connection.execute(
        "INSERT INTO messages (timestamp, server, channel, msg_type, content)"
        " VALUES (1, 's', '#c', 'chat', 'old one')"
    )
    connection.close()

    history = ChatHistory.open(path, "s")

    assert history.unavailable_reason is None
    (row,) = history.recent("#c", 10)
    assert (row.content, row.rank, row.reputation) == ("old one", None, None)
    assert backup_path(path, 1).exists()

    assert history.clear() is True
    assert not backup_path(path, 1).exists()
    history.close()


def test_failed_step_rolls_back_and_keeps_version(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    connection, _ = open_and_migrate(path)

    def broken(conn):
        conn.execute("CREATE TABLE half_done (id INTEGER)")
        raise sqlite3.OperationalError("boom")

    next_version = TARGET_VERSION + 1
    monkeypatch.setitem(migrations.MIGRATIONS, next_version, broken)
    with pytest.raises(sqlite3.OperationalError):
        migrate(connection, path, target_version=next_version)

    assert get_version(connection) == TARGET_VERSION
    assert "half_done" not in _tables(connection)
    connection.close()


def test_damaged_file_falls_back_to_memory(tmp_path):
    path = tmp_path / "history.db"
    path.write_bytes(b"this is not a database at all" * 100)

    connection, reason = open_and_migrate(path)

    assert reason
    assert get_version(connection) == TARGET_VERSION
    connection.close()
