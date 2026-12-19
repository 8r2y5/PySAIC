import tkinter
from datetime import datetime

import pytest

from pysaic.history.types import HistoryRow, MessageType
from pysaic.ui.history.renderer import (
    DATE_DIVIDER_TAG,
    ChatLine,
    date_divider_text,
    faction_tag,
    render_messages,
    row_to_line,
)
from pysaic.ui.hyper_links import HyperlinkManager


@pytest.fixture()
def text(root):
    root.withdraw()
    return tkinter.Text(root)


def _lines(widget):
    return widget.get("1.0", "end-1c").split("\n")


def _render(widget, *lines, **kwargs):
    render_messages(widget, HyperlinkManager(widget), lines, **kwargs)


AT = datetime(2026, 12, 4, 21, 30, 15)


def test_chat_line_layout_and_tags(text):
    _render(
        text,
        ChatLine(AT, "hello stalkers", author="Wolf", author_tags=["Duty"]),
    )

    assert _lines(text) == ["[21:30:15] Wolf: hello stalkers"]
    assert "Time" in text.tag_names("1.0")
    assert "Duty" in text.tag_names("1.11")
    assert "Text" in text.tag_names("1.20")
    assert str(text.cget("state")) == "disabled"


def test_dm_line_shows_arrow(text):
    _render(
        text,
        ChatLine(
            AT,
            "psst",
            author="Wolf",
            author_tags=["Duty"],
            target="Me",
            target_tags=["Loner"],
        ),
    )
    assert _lines(text) == ["[21:30:15] Wolf -> Me: psst"]
    assert "DM" in text.tag_names("1.16")
    assert "Loner" in text.tag_names("1.20")


def test_notice_without_author(text):
    _render(text, ChatLine(AT, "Welcome", content_tags=["Information"]))
    assert _lines(text) == ["[21:30:15] Welcome"]
    assert "Information" in text.tag_names("1.12")


def test_highlight_covers_the_whole_line_only(text):
    _render(
        text,
        ChatLine(AT, "hi Me", author="Wolf", highlight=True),
        ChatLine(AT, "next", author="Wolf"),
    )
    assert "Highlight" in text.tag_names("1.0")
    assert "Highlight" in text.tag_names("1.15")
    assert "Highlight" not in text.tag_names("2.0")


def test_content_is_normalized_unless_asked_not_to(text):
    _render(
        text,
        ChatLine(AT, "ж %c[255,0,0]red", author="A"),
        ChatLine(AT, "ж", author="B", normalize=False),
    )
    assert _lines(text) == ["[21:30:15] A: ? red", "[21:30:15] B: ж"]


def test_date_divider_when_day_changes(text):
    _render(text, ChatLine(datetime(2026, 12, 3, 23, 59), "late", author="A"))
    _render(
        text, ChatLine(datetime(2026, 12, 3, 23, 59, 30), "same", author="A")
    )
    _render(text, ChatLine(datetime(2026, 12, 4, 0, 1), "early", author="A"))

    lines = _lines(text)
    assert lines == [
        "[23:59:00] A: late",
        "[23:59:30] A: same",
        date_divider_text(datetime(2026, 12, 4).date()),
        "[00:01:00] A: early",
    ]
    assert lines[2] == "─── 2026-12-04 ───"
    assert DATE_DIVIDER_TAG in text.tag_names("3.0")


def test_divider_before_first_history_line(text):
    _render(
        text,
        ChatLine(datetime(2026, 12, 1, 10, 0), "old", author="A"),
        ChatLine(datetime(2026, 12, 2, 10, 0), "newer", author="A"),
        divider_before_first=True,
    )
    assert _lines(text) == [
        "─── 2026-12-01 ───",
        "[10:00:00] A: old",
        "─── 2026-12-02 ───",
        "[10:00:00] A: newer",
    ]


def test_links_are_clickable(text):
    _render(text, ChatLine(AT, "see https://example.com now", author="A"))
    index = text.search("https", "1.0")
    assert "hyper" in text.tag_names(index)


def _row(**kwargs):
    defaults = dict(
        id=1,
        timestamp=int(AT.timestamp()),
        server="s",
        channel="#chan",
        msg_type=MessageType.chat,
        content="hello",
        faction="Duty",
        nick="Wolf",
        username="w",
        host="h",
        hits=3,
    )
    defaults.update(kwargs)
    return HistoryRow(**defaults)


def test_row_to_line_chat():
    line = row_to_line(_row(content="hey Me"), own_nick="Me")
    assert line.author == "Wolf"
    assert line.author_tags == ["Duty"]
    assert line.highlight is True
    assert line.created_at == AT
    assert line.message_id == 1


def test_row_to_line_own_message():
    line = row_to_line(_row(nick="Me", content="ж"), own_nick="Me")
    assert line.author_tags == ["Duty", "OwnMessage"]
    assert line.highlight is False
    assert line.normalize is False


def test_row_to_line_private_messages():
    received = row_to_line(
        _row(msg_type=MessageType.pm, channel="wolf"), own_nick="Me"
    )
    sent = row_to_line(
        _row(msg_type=MessageType.pm, channel="wolf", nick="Me"),
        own_nick="Me",
    )
    assert received.target == "Me"
    assert sent.target == "wolf"


def test_row_to_line_private_message_targets_use_chat_users():
    class User:
        def __init__(self, name, faction):
            self.name = name
            self.faction = faction

    chat_users = {"Wolf": User("Wolf", "Duty"), "Me": User("Me", "Freedom")}
    received = row_to_line(
        _row(msg_type=MessageType.pm, channel="wolf"),
        own_nick="Me",
        chat_users=chat_users,
    )
    sent = row_to_line(
        _row(msg_type=MessageType.pm, channel="wolf", nick="Me"),
        own_nick="Me",
        chat_users=chat_users,
    )
    gone = row_to_line(
        _row(msg_type=MessageType.pm, channel="ghost", nick="Me"),
        own_nick="Me",
        chat_users=chat_users,
    )
    assert received.target_tags == ["Freedom", "OwnMessage"]
    assert sent.target == "Wolf"
    assert sent.target_tags == ["Duty"]
    assert gone.target == "ghost"
    assert gone.target_tags == ["Anonymous"]


def test_row_to_line_private_message_target_keeps_faction_of_then():
    class User:
        def __init__(self, name, faction):
            self.name = name
            self.faction = faction

    chat_users = {"Wolf": User("Wolf", "Duty"), "Me": User("Me", "Freedom")}
    received = row_to_line(
        _row(msg_type=MessageType.pm, channel="wolf", target_faction="Duty"),
        own_nick="Me",
        chat_users=chat_users,
    )
    sent = row_to_line(
        _row(
            msg_type=MessageType.pm,
            channel="wolf",
            nick="Me",
            target_faction="Freedom",
        ),
        own_nick="Me",
        chat_users=chat_users,
    )
    gone = row_to_line(
        _row(
            msg_type=MessageType.pm,
            channel="ghost",
            nick="Me",
            target_faction="Duty",
        ),
        own_nick="Me",
        chat_users=chat_users,
    )
    assert received.target_tags == ["Duty", "OwnMessage"]
    assert sent.target == "Wolf"
    assert sent.target_tags == ["Freedom"]
    assert gone.target_tags == ["Duty"]


def test_row_to_line_death_uses_reporter():
    line = row_to_line(
        _row(msg_type=MessageType.death, display_name="Reporter"),
        own_nick="Me",
    )
    assert line.author == "Reporter"


def test_row_to_line_system():
    line = row_to_line(
        _row(msg_type=MessageType.system, nick=None, faction=None),
        own_nick="Me",
    )
    assert line.author is None
    assert line.content_tags == ["Information"]


def test_faction_tag_accepts_names_values_and_junk():
    assert faction_tag("Duty") == "Duty"
    assert faction_tag("actor_dolg") == "Duty"
    assert faction_tag("nonsense") == "Anonymous"
