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
# the widget remembers the day of its first and last line here
_LAST_DATE_ATTRIBUTE = "_pysaic_last_rendered_date"
_FIRST_DATE_ATTRIBUTE = "_pysaic_first_rendered_date"
# called with the number of lines that arrived while the user was reading
# further up (the view did not follow them)
UNSEEN_LINES_CALLBACK = "pysaic_on_unseen_lines"
# called after any lines were appended at the bottom
LINES_ADDED_CALLBACK = "pysaic_on_lines_added"
_PREPEND_MARK = "pysaic_prepend"
NO_TAGS = ()
# every author name carries this tag (hover, right-click menu)
AUTHOR_TAG = "Author"
# ... and, when known, "ident:nick!user@host"
IDENTITY_TAG_PREFIX = "ident:"
# set on a widget while it shows an old stretch of history: live lines
# are not added then (they're counted for the Jump to Present button)
HISTORY_WINDOW_ATTRIBUTE = "pysaic_history_window"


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
    # (nick, user, host) of whoever sent it, when known
    identity: Optional[tuple[str, str, str]] = None


def identity_tag(identity: tuple[str, str, str]) -> str:
    nick, username, host = identity
    return f"{IDENTITY_TAG_PREFIX}{nick}!{username}@{host}"


def parse_identity_tag(tag: str) -> Optional[tuple[str, str, str]]:
    if not tag.startswith(IDENTITY_TAG_PREFIX):
        return None
    address = tag[len(IDENTITY_TAG_PREFIX) :]
    nick, _, rest = address.partition("!")
    username, _, host = rest.rpartition("@")
    if not (nick and username and host):
        return None
    return nick, username, host


def date_divider_text(day: date) -> str:
    return f"─── {day:%Y-%m-%d} ───"


def is_at_bottom(widget: Text) -> bool:
    """The newest line is in view (the chat follows new messages)."""
    if widget.yview()[1] >= 0.999:
        return True
    # The fraction is not exact: Tk estimates the height of lines it has
    # not drawn yet, and in a short chat a few pixels already push it
    # below the threshold. So also ask where the last line is drawn: at
    # least half of it on screen counts as the bottom.
    info = widget.dlineinfo("end-1c")
    if info is None:
        return False
    _, y, _, height, _ = info
    return y + height / 2 <= widget.winfo_height()


def _is_empty(widget: Text) -> bool:
    return widget.compare("end-1c", "==", "1.0")


def _start_new_line(widget: Text):
    if not _is_empty(widget):
        widget.insert(END, "\n")
    widget.tag_remove("Highlight", "end-1c", "end")


def _insert_date_divider(widget: Text, day: date):
    _start_new_line(widget)
    widget.insert(END, date_divider_text(day), DATE_DIVIDER_TAG)


def _insert_body(widget: Text, hyperlinks, line: ChatLine, at: str):
    """Time, author and text of one line, inserted at `at`."""
    widget.insert(at, f"[{line.created_at.strftime(TIME_FORMAT)}] ", "Time")

    content = line.content or ""
    if line.normalize:
        content = normalize_content(content)

    if line.author is not None:
        author_tags = list(line.author_tags) + [AUTHOR_TAG]
        if line.identity:
            author_tags.append(identity_tag(line.identity))
        widget.insert(at, line.author, author_tags)
        if line.target is not None:
            widget.insert(at, " -> ", "DM")
            widget.insert(at, line.target, list(line.target_tags))
        content = f": {content}"

    add_content_of_message_to_messages_list(
        widget, hyperlinks, content, list(line.content_tags), at=at
    )


def _append_line(widget: Text, hyperlinks, line: ChatLine, divider: bool):
    day = line.created_at.date()
    if _is_empty(widget):
        setattr(widget, _FIRST_DATE_ATTRIBUTE, day)
    last_day = getattr(widget, _LAST_DATE_ATTRIBUTE, None)
    if divider or (last_day is not None and day != last_day):
        _insert_date_divider(widget, day)
    setattr(widget, _LAST_DATE_ATTRIBUTE, day)

    _start_new_line(widget)
    line_start = widget.index("end-1c")
    _insert_body(widget, hyperlinks, line, END)

    if line.highlight:
        widget.tag_add("Highlight", line_start, "end")


def render_messages(
    widget: Text,
    hyperlinks,
    lines: Iterable[ChatLine],
    *,
    tail: bool = True,
    divider_before_first: bool = False,
    from_history: bool = False,
):
    """
    Append lines at the bottom of the widget. Keeps following the chat if
    the newest line was in view; otherwise the view stays where the user
    is reading and the widget's UNSEEN_LINES_CALLBACK hears how many lines
    came in. A date divider goes between two lines from different days
    (and before the first one if divider_before_first).

    While the widget shows an old stretch of history, live lines are only
    counted; `from_history` lines (that stretch itself) are added quietly.
    """
    if not from_history and getattr(widget, HISTORY_WINDOW_ATTRIBUTE, False):
        lines = list(lines)
        callback = getattr(widget, UNSEEN_LINES_CALLBACK, None)
        if lines and callback is not None:
            callback(len(lines))
        return
    follow = _is_empty(widget) or is_at_bottom(widget)
    count = 0
    widget.config(state=NORMAL)
    try:
        for index, line in enumerate(lines):
            _append_line(
                widget,
                hyperlinks,
                line,
                divider=divider_before_first and index == 0,
            )
            count += 1
    finally:
        if follow and tail:
            widget.see(END)
        widget.config(state=DISABLED)

    if not count:
        return
    if not (follow and tail) and not from_history:
        callback = getattr(widget, UNSEEN_LINES_CALLBACK, None)
        if callback is not None:
            callback(count)
    callback = getattr(widget, LINES_ADDED_CALLBACK, None)
    if callback is not None:
        callback()


def prepend_messages(widget: Text, hyperlinks, lines: Iterable[ChatLine]):
    """
    Insert older lines (oldest first) above everything in the widget, with
    date dividers, and merge the divider at the old top when both sides of
    it are the same day. Returns how many lines were added.
    """
    lines = list(lines)
    if not lines:
        return 0
    widget.config(state=NORMAL)
    try:
        had_content = not _is_empty(widget)
        old_first_day = getattr(widget, _FIRST_DATE_ATTRIBUTE, None)
        top_is_divider = had_content and DATE_DIVIDER_TAG in widget.tag_names(
            "1.0"
        )
        last_day = lines[-1].created_at.date()
        if top_is_divider and old_first_day == last_day:
            widget.delete("1.0", "2.0")
            top_is_divider = False

        widget.mark_set(_PREPEND_MARK, "1.0")
        widget.mark_gravity(_PREPEND_MARK, "right")
        previous_day = None
        for line in lines:
            day = line.created_at.date()
            if day != previous_day:
                widget.insert(
                    _PREPEND_MARK, date_divider_text(day), DATE_DIVIDER_TAG
                )
                widget.insert(_PREPEND_MARK, "\n", NO_TAGS)
            previous_day = day
            line_start = widget.index(_PREPEND_MARK)
            _insert_body(widget, hyperlinks, line, _PREPEND_MARK)
            widget.insert(_PREPEND_MARK, "\n", NO_TAGS)
            if line.highlight:
                widget.tag_add("Highlight", line_start, _PREPEND_MARK)

        if had_content:
            if (
                not top_is_divider
                and old_first_day is not None
                and old_first_day != last_day
            ):
                widget.insert(
                    _PREPEND_MARK,
                    date_divider_text(old_first_day),
                    DATE_DIVIDER_TAG,
                )
                widget.insert(_PREPEND_MARK, "\n", NO_TAGS)
        else:
            # nothing below: drop the newline after the last line
            widget.delete("end-2c", "end-1c")
            setattr(widget, _LAST_DATE_ATTRIBUTE, last_day)
        widget.mark_unset(_PREPEND_MARK)
        setattr(widget, _FIRST_DATE_ATTRIBUTE, lines[0].created_at.date())
    finally:
        widget.config(state=DISABLED)
    return len(lines)


def clear_messages(widget: Text):
    widget.config(state=NORMAL)
    widget.delete("1.0", END)
    widget.config(state=DISABLED)
    for attribute in (_FIRST_DATE_ATTRIBUTE, _LAST_DATE_ATTRIBUTE):
        if hasattr(widget, attribute):
            delattr(widget, attribute)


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


def _known_user(chat_users, nick: str):
    """The chat user with this nick, any letter case (IRC nicks ignore it)."""
    if not chat_users or not nick:
        return None
    folded = nick.casefold()
    for user_nick, user in chat_users.items():
        if user_nick.casefold() == folded:
            return user
    return None


def _user_tags(user, own_nick: str) -> list[str]:
    tags = [faction_tag(getattr(user, "faction", None))]
    if own_nick and getattr(user, "name", None) == own_nick:
        tags.append("OwnMessage")
    return tags


def row_to_line(row: HistoryRow, own_nick: str, chat_users=None) -> ChatLine:
    """
    How a stored message looks in the chat. `chat_users` (nick -> ChatUser)
    gives the private message target its real nick (the stored channel name
    is lowercase); its faction colour is the one stored with the
    conversation at that time, or the current one when none is stored.
    """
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
            line.identity = row.identity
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
        identity=row.identity,
    )
    if row.msg_type == MessageType.pm:
        sent_by_us = bool(own_nick) and row.nick == own_nick
        target = row.channel if sent_by_us else own_nick
        user = _known_user(chat_users, target)
        line.target = user.name if user and user.name else target
        line.target_tags = (
            _user_tags(user, own_nick)
            if user
            else [FactionsEnum.Anonymous.name]
        )
        if row.target_faction:
            line.target_tags[0] = faction_tag(row.target_faction)
    elif row.msg_type in (MessageType.chat, MessageType.travel):
        line.highlight = bool(
            own_nick
            and row.nick != own_nick
            and own_nick in (row.content or "")
        )
    return line
