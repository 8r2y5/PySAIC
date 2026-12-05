from datetime import date, datetime

import pytest

from pysaic.history.export import (
    ExportEntry,
    default_file_name,
    describe_filter,
    entry_from_line,
    entry_from_row,
    escape_markdown,
    render,
    to_md,
    to_txt,
)
from pysaic.history.migrations import open_and_migrate
from pysaic.history.repository import HistoryRepository
from pysaic.history.types import HistoryRow, SearchFilter

WOLF = ExportEntry(
    datetime(2026, 12, 1, 9, 5, 0),
    "going to *Rostok*",
    author="Wolf",
    faction="Clear Sky",
    address="wolf@duty.base",
)
NOTICE = ExportEntry(datetime(2026, 12, 2, 10, 0, 0), "You are now AFK.")


def _row(**fields):
    values = dict(
        id=1,
        timestamp=int(datetime(2026, 12, 1, 12, 0).timestamp()),
        server="irc",
        channel="#main",
        msg_type="chat",
        content="hello",
        faction="Clear_Sky",
        nick="Wolf",
        username="wolf",
        host="duty.base",
        hits=3,
    )
    values.update(fields)
    return HistoryRow(**values)


def test_txt_lines():
    assert to_txt([WOLF, NOTICE], include_address=False) == (
        "[2026-12-01 09:05:00] [Clear Sky] Wolf: going to *Rostok*\n"
        "[2026-12-02 10:00:00] You are now AFK.\n"
    )
    assert to_txt([WOLF], include_address=True) == (
        "[2026-12-01 09:05:00] [Clear Sky] Wolf (wolf@duty.base): "
        "going to *Rostok*\n"
    )


def test_markdown_has_summary_and_one_heading_per_day():
    text = to_md([WOLF, NOTICE], True, ["Scope: chat history"])
    assert text.splitlines() == [
        "# PySAIC chat export",
        "",
        "- Scope: chat history",
        "- Messages: 2",
        "- Covers: 2026-12-01 09:05 to 2026-12-02 10:00",
        "",
        "### 2026-12-01",
        "",
        "- **09:05:00** \\[Clear Sky\\] **Wolf** (`wolf@duty.base`): "
        "going to \\*Rostok\\*",
        "",
        "### 2026-12-02",
        "",
        "- **10:00:00** *You are now AFK.*",
    ]
    assert render([WOLF], "md", False, []) == to_md([WOLF], False, [])
    assert render([WOLF], "txt", False, []) == to_txt([WOLF], False)


def test_escape_markdown():
    assert escape_markdown("a_b*c`d[e]#") == "a\\_b\\*c\\`d\\[e\\]\\#"


def test_entry_from_row():
    entry = entry_from_row(_row(), "Me")
    assert (entry.author, entry.faction, entry.address) == (
        "Wolf",
        "Clear Sky",
        "wolf@duty.base",
    )
    death = entry_from_row(_row(msg_type="death", display_name="Ivan"), "Me")
    assert death.author == "Ivan"
    to_us = entry_from_row(_row(msg_type="pm", channel="wolf"), "Me")
    assert to_us.author == "Wolf -> Me"
    from_us = entry_from_row(
        _row(msg_type="pm", channel="wolf", nick="Me", username=""), "Me"
    )
    assert from_us.author == "Me -> wolf"
    assert from_us.address is None
    notice = entry_from_row(_row(msg_type="system", nick=None), "Me")
    assert notice.author is None and notice.faction is None


def test_entry_from_chat_line():
    entry = entry_from_line(
        date(2026, 12, 1),
        "09:05:00",
        "Fox -> Me: psst: hi",
        "Fox",
        "Clear_Sky",
        ("Fox", "fox", "free.dom"),
    )
    assert entry.created_at == datetime(2026, 12, 1, 9, 5)
    assert entry.author == "Fox -> Me"
    assert entry.text == "psst: hi"
    assert entry.faction == "Clear Sky"
    assert entry.address == "fox@free.dom"
    notice = entry_from_line(
        date(2026, 12, 1), "09:05:00", "Saved: yes", None, None, None
    )
    assert notice.author is None and notice.text == "Saved: yes"


def test_describe_filter():
    lines = describe_filter(
        SearchFilter(
            author="Wolf",
            faction="Clear_Sky",
            date_from=date(2026, 12, 1),
            include_events=False,
        )
    )
    assert lines == [
        "Dates: 2026-12-01 to today",
        "Author: Wolf",
        "Faction: Clear Sky",
        "Channel: all channels",
        "Deaths, travels and notices: left out",
        "Blocked users and words: left out",
    ]


def test_default_file_name():
    assert (
        default_file_name("md", datetime(2026, 12, 5, 22, 7))
        == "pysaic-chat-2026-12-05-2207.md"
    )


@pytest.fixture()
def repo(tmp_path):
    connection, _ = open_and_migrate(tmp_path / "history.db")
    yield HistoryRepository(connection, "irc.example.org")
    connection.close()


def test_export_rows_are_all_matches_oldest_first(repo):
    user = repo.touch_identity("Wolf", "wolf", "a.host")
    for second in range(300):
        repo.insert_message("#main", "chat", f"m{second}", 1000 + second, user)
    repo.insert_message("#main", "death", "died", 5000, user)

    rows = repo.export_rows(SearchFilter())
    assert len(rows) == 301
    assert rows[0].content == "m0"
    assert rows[-1].content == "died"
    no_events = repo.export_rows(SearchFilter(include_events=False))
    assert len(no_events) == 300
