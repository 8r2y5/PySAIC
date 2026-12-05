from datetime import datetime

import pytest

from pysaic.entities import IrcUser
from pysaic.enums import FactionsEnum
from pysaic.history.service import ChatHistory
from pysaic.history.types import (
    INITIAL_MESSAGES_MAX,
    INITIAL_MESSAGES_MIN,
    MessageType,
    clamp_initial_messages,
    clamp_retention_days,
)


@pytest.fixture()
def history(tmp_path):
    history = ChatHistory.open(tmp_path / "history.db", "irc.example.org")
    yield history
    history.close()


def test_disabled_history_does_nothing():
    history = ChatHistory()
    assert history.enabled is False
    assert history.touch(IrcUser("a", "b", "c")) is None
    assert history.record("#c", MessageType.chat, "x", author="a") is None
    assert history.recent("#c", 10) == []
    assert history.prune(30) == 0
    assert history.clear() is False


def test_touch_needs_full_address(history):
    assert history.touch(IrcUser("Wolf", None, None)) is None
    assert history.touch("NickServ") is None
    assert history.touch(IrcUser("Wolf", "wolf", "a.host")) is not None


def test_nick_change_counts_both_nicks(history):
    history.nick_changed(IrcUser("Old", "id", "host"), "New")
    repo = history.repository
    assert repo.identities("Old")[0]["hits"] == 1
    assert repo.identities("New")[0]["hits"] == 1
    assert repo.identities("New")[0]["host"] == "host"


def test_record_links_identity_faction_and_time(history):
    author = IrcUser("Wolf", "wolf", "a.host")
    history.touch(author)
    created = datetime(2026, 12, 4, 21, 30, 15)

    message_id = history.record(
        "#Chan",
        MessageType.chat,
        "Привет",
        author=author,
        faction=FactionsEnum.Duty,
        created_at=created,
    )

    row = history.recent("#chan", 5)[0]
    assert row.id == message_id
    assert row.nick == "Wolf"
    assert row.host == "a.host"
    assert row.faction == "Duty"
    assert row.content == "Привет"
    assert row.created_at == created


def test_record_display_name_only_when_different(history):
    history.record(
        "#c", MessageType.chat, "a", author="Wolf", display_name="Wolf"
    )
    history.record(
        "#c", MessageType.death, "b", author="Wolf", display_name="Rep"
    )
    first, second = history.recent("#c", 5)
    assert first.display_name is None
    assert second.author == "Rep"


def test_record_system_message_without_author(history):
    history.record("#c", MessageType.system, "Welcome")
    row = history.recent("#c", 1)[0]
    assert row.user_id is None
    assert row.msg_type == "system"


def test_record_without_channel_is_skipped(history):
    assert history.record("", MessageType.chat, "lost") is None


def test_database_errors_are_swallowed(history, caplog):
    history.connection.close()
    assert history.record("#c", MessageType.chat, "x") is None
    assert history.recent("#c", 5) == []
    assert "Chat history" in caplog.text


def test_newer_file_reports_reason(tmp_path):
    path = tmp_path / "history.db"
    history = ChatHistory.open(path, "s")
    history.connection.execute("PRAGMA user_version = 42")
    history.close()

    history = ChatHistory.open(path, "s")
    assert history.enabled
    assert "newer" in history.unavailable_reason
    history.close()


def test_clamps():
    assert clamp_initial_messages(10) == INITIAL_MESSAGES_MIN
    assert clamp_initial_messages(999) == INITIAL_MESSAGES_MAX
    assert clamp_initial_messages("120") == 120
    assert clamp_initial_messages("x") == 100
    assert clamp_retention_days(90) == 90
    assert clamp_retention_days(7) == 0
    assert clamp_retention_days(None) == 0


def test_next_message_id(history):
    assert history.next_message_id() == 1
    first = history.record("#c", MessageType.chat, "a")
    assert history.next_message_id() == first + 1
    assert ChatHistory().next_message_id() is None
