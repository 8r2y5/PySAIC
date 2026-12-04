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


def _tables(connection):
    return {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }


def test_new_file_gets_v1_schema_and_settings(tmp_path):
    path = tmp_path / "history.db"
    connection, reason = open_and_migrate(path)

    assert reason is None
    assert get_version(connection) == TARGET_VERSION == 1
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

    def v2(conn):
        conn.execute("ALTER TABLE messages ADD COLUMN extra TEXT")

    def v3(conn):
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY)")

    monkeypatch.setitem(migrations.MIGRATIONS, 2, v2)
    monkeypatch.setitem(migrations.MIGRATIONS, 3, v3)
    migrate(connection, path, target_version=3)

    assert get_version(connection) == 3
    assert "notes" in _tables(connection)
    backup = backup_path(path, 1)
    assert backup.name == "history.db.v1.bak"
    copy = sqlite3.connect(backup)
    assert copy.execute("PRAGMA user_version").fetchone()[0] == 1
    assert copy.execute("SELECT content FROM messages").fetchone()[0] == "kept"
    copy.close()
    connection.close()


def test_failed_step_rolls_back_and_keeps_version(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    connection, _ = open_and_migrate(path)

    def broken(conn):
        conn.execute("CREATE TABLE half_done (id INTEGER)")
        raise sqlite3.OperationalError("boom")

    monkeypatch.setitem(migrations.MIGRATIONS, 2, broken)
    with pytest.raises(sqlite3.OperationalError):
        migrate(connection, path, target_version=2)

    assert get_version(connection) == 1
    assert "half_done" not in _tables(connection)
    connection.close()


def test_damaged_file_falls_back_to_memory(tmp_path):
    path = tmp_path / "history.db"
    path.write_bytes(b"this is not a database at all" * 100)

    connection, reason = open_and_migrate(path)

    assert reason
    assert get_version(connection) == TARGET_VERSION
    connection.close()
