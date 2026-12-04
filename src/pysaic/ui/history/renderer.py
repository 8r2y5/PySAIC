"""
The one place that writes chat lines into a chat Text widget.

Live messages and messages loaded from the history database both become
ChatLine objects and go through render_messages(), so the widget can be
swapped later without touching where the lines come from.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from tkinter import DISABLED, END, NORMAL, Text
from typing import Iterable, Optional

from pysaic.enums import FactionsEnum
from pysaic.history.types import HistoryRow, MessageType
from pysaic.use_cases.ui.utils import (
    add_content_of_message_to_messages_list,
    normalize_content,
)

DATE_DIVIDER_TAG = "DateDivider"
TIME_FORMAT = "%H:%M:%S"
# the widget remembers the day of its last line here
_LAST_DATE_ATTRIBUTE = "_pysaic_last_rendered_date"


@dataclass
class ChatLine:
    created_at: datetime
    content: str
    author: Optional[str] = None
    author_tags: list[str] = field(default_factory=list)
    # private messages show "author -> target"
    target: Optional[str] = None
    target_tags: list[str] = field(default_factory=list)
    content_tags: list[str] = field(default_factory=lambda: ["Text"])
    highlight: bool = False
    message_id: Optional[int] = None
    normalize: bool = True


def date_divider_text(day: date) -> str:
    return f"─── {day:%Y-%m-%d} ───"


def _is_empty(widget: Text) -> bool:
    return widget.compare("end-1c", "==", "1.0")


def _start_new_line(widget: Text):
    if not _is_empty(widget):
        widget.insert(END, "\n")
    widget.tag_remove("Highlight", "end-1c", "end")


def _insert_date_divider(widget: Text, day: date):
    _start_new_line(widget)
    widget.insert(END, date_divider_text(day), DATE_DIVIDER_TAG)


def _append_line(widget: Text, hyperlinks, line: ChatLine, divider: bool):
    day = line.created_at.date()
    last_day = getattr(widget, _LAST_DATE_ATTRIBUTE, None)
    if divider or (last_day is not None and day != last_day):
        _insert_date_divider(widget, day)
    setattr(widget, _LAST_DATE_ATTRIBUTE, day)

    _start_new_line(widget)
    line_start = widget.index("end-1c")
    widget.insert(END, f"[{line.created_at.strftime(TIME_FORMAT)}] ", "Time")

    content = line.content or ""
    if line.normalize:
        content = normalize_content(content)

    if line.author is not None:
        widget.insert(END, line.author, list(line.author_tags))
        if line.target is not None:
            widget.insert(END, " -> ", "DM")
            widget.insert(END, line.target, list(line.target_tags))
        content = f": {content}"

    add_content_of_message_to_messages_list(
        widget, hyperlinks, content, list(line.content_tags)
    )

    if line.highlight:
        widget.tag_add("Highlight", line_start, "end")


def render_messages(
    widget: Text,
    hyperlinks,
    lines: Iterable[ChatLine],
    *,
    tail: bool = True,
    divider_before_first: bool = False,
):
    """
    Append lines at the bottom of the widget. Keeps following the chat if
    the view was at the bottom. A date divider goes between two lines from
    different days (and before the first one if divider_before_first).
    """
    is_at_bottom = widget.yview()[1] > 0.95
    widget.config(state=NORMAL)
    try:
        for index, line in enumerate(lines):
            _append_line(
                widget,
                hyperlinks,
                line,
                divider=divider_before_first and index == 0,
            )
    finally:
        if is_at_bottom and tail:
            widget.see(END)
        widget.config(state=DISABLED)


def faction_tag(faction) -> str:
    """Text tag for a faction given as enum, name or value."""
    if isinstance(faction, FactionsEnum):
        return faction.name
    if faction in FactionsEnum.__members__:
        return faction
    try:
        return FactionsEnum(faction).name
    except ValueError:
        return FactionsEnum.Anonymous.name


def row_to_line(row: HistoryRow, own_nick: str) -> ChatLine:
    """How a stored message looks in the chat."""
    if row.msg_type == MessageType.system:
        line = ChatLine(
            created_at=row.created_at,
            content=row.content,
            content_tags=["Information"],
            message_id=row.id,
        )
        if row.nick:
            line.author = row.nick
            line.author_tags = [faction_tag(row.faction)]
        return line

    author = row.author or "?"
    author_tags = [faction_tag(row.faction)]
    if own_nick and row.nick == own_nick:
        author_tags.append("OwnMessage")

    line = ChatLine(
        created_at=row.created_at,
        content=row.content,
        author=author,
        author_tags=author_tags,
        message_id=row.id,
        # the live chat shows our own text as typed
        normalize=not (own_nick and row.nick == own_nick),
    )
    if row.msg_type == MessageType.pm:
        sent_by_us = bool(own_nick) and row.nick == own_nick
        line.target = row.channel if sent_by_us else own_nick
        line.target_tags = [FactionsEnum.Anonymous.name]
    elif row.msg_type in (MessageType.chat, MessageType.travel):
        line.highlight = bool(
            own_nick
            and row.nick != own_nick
            and own_nick in (row.content or "")
        )
    return line
