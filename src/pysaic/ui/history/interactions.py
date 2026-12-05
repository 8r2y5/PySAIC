"""
Hovering a message author and right-clicking a message, in a chat tab or
in the history search results.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from tkinter import Menu, TclError, Text
from typing import Callable, Optional

from pysaic.enums import FactionsEnum
from pysaic.history.types import IdentityInfo, compact_hits
from pysaic.ui.history.renderer import (
    AUTHOR_TAG,
    DATE_DIVIDER_TAG,
    UNKNOWN_HOST_MARK,
    parse_identity_tag,
)
from pysaic.ui.tooltip import ToolTip

logger = logging.getLogger(__name__)

_LINE_PATTERN = re.compile(r"^\[(\d{2}:\d{2}:\d{2})\] (.*)$", re.DOTALL)
_DAY_PATTERN = re.compile(r"(\d{4})-(\d{2})-(\d{2})")

# (nick, user or None, host or None) -> what the history knows about it
IdentityLookup = Callable[
    [str, Optional[str], Optional[str]], Optional[IdentityInfo]
]


@dataclass
class MessageRef:
    """One chat line as the user sees it."""

    day: date
    time: str
    # everything after the time, e.g. "Wolf: hello"
    text: str
    author: Optional[str] = None
    faction: Optional[str] = None
    identity: Optional[tuple[str, str, str]] = None
    line_start: str = "1.0"

    @property
    def nick(self) -> Optional[str]:
        """IRC nick of the sender (death reports show a character name)."""
        if self.identity:
            return self.identity[0]
        return self.author

    def with_timestamp(self) -> str:
        """[YYYY-MM-DD HH:MM:SS] [Faction] Author: Message"""
        faction = f"[{self.faction}] " if self.author and self.faction else ""
        return f"[{self.day:%Y-%m-%d} {self.time}] {faction}{self.text}"


def _day_above(widget: Text, index: str) -> date:
    """Day of the nearest date line above; today when there is none."""
    found = widget.tag_prevrange(DATE_DIVIDER_TAG, index)
    if found:
        match = _DAY_PATTERN.search(widget.get(*found))
        if match:
            year, month, day = (int(part) for part in match.groups())
            return date(year, month, day)
    return datetime.now().date()


def message_at(widget: Text, index: str) -> Optional[MessageRef]:
    """The message on the line at `index`, None for date lines."""
    line_start = widget.index(f"{index} linestart")
    line_end = widget.index(f"{index} lineend")
    if DATE_DIVIDER_TAG in widget.tag_names(line_start):
        return None
    match = _LINE_PATTERN.match(widget.get(line_start, line_end))
    if not match:
        return None
    time, text = match.groups()
    ref = MessageRef(
        day=_day_above(widget, line_start),
        time=time,
        text=text.removeprefix(UNKNOWN_HOST_MARK),
        line_start=line_start,
    )
    found = widget.tag_nextrange(AUTHOR_TAG, line_start, line_end)
    if found:
        start, end = found
        ref.author = widget.get(start, end).removeprefix(UNKNOWN_HOST_MARK)
        for tag in widget.tag_names(f"{end} -1c"):
            if tag in FactionsEnum.__members__:
                ref.faction = tag
            identity = parse_identity_tag(tag)
            if identity:
                ref.identity = identity
    return ref


def identity_text(
    ref: MessageRef, info: Optional[IdentityInfo]
) -> Optional[str]:
    """nick!user@host (hits: N)"""
    if info is not None:
        return f"{info.address} (hits: {info.hits})"
    if ref.identity:
        nick, username, host = ref.identity
        return f"{nick}!{username}@{host}"
    return None


def tooltip_text(ref: MessageRef, info: Optional[IdentityInfo]) -> str:
    nick = ref.nick
    if info is None:
        if ref.identity:
            return identity_text(ref, None)
        return f"{nick}\nNo IRC address saved yet"
    lines = [info.address]
    if ref.identity is None:
        lines[0] += " (most used)"
    lines.append(compact_hits(info.hits))
    if info.unrecognised:
        lines.append(
            f"(!) Unrecognised address. {nick} usually writes from "
            f"{info.primary_username}@{info.primary_host} "
            f"({compact_hits(info.primary_hits)})"
        )
    elif not info.is_primary:
        lines.append(
            f"Most used: {info.primary_username}@{info.primary_host} "
            f"({compact_hits(info.primary_hits)})"
        )
    return "\n".join(lines)


class AuthorToolTip(ToolTip):
    def __init__(self, widget: Text, pysaic_config, interactions):
        super().__init__(widget, None, pysaic_config)
        self.interactions = interactions

    def _get_tooltip_text(self, event):
        try:
            index = self.widget.index(f"@{event.x},{event.y}")
            if AUTHOR_TAG not in self.widget.tag_names(index):
                return ""
            ref = message_at(self.widget, index)
        except TclError:
            return ""
        if ref is None or not ref.author:
            return ""
        return tooltip_text(ref, self.interactions.identity_info(ref))


class ChatInteractions:
    """
    Author hover and the right-click menu of one Text widget showing chat
    lines. `extra_items(ref)` adds (label, command) entries on top.
    """

    def __init__(
        self,
        widget: Text,
        pysaic_config,
        identity_lookup: IdentityLookup,
        on_filter_author: Optional[Callable[[str], None]] = None,
        extra_items: Optional[
            Callable[[MessageRef], list[tuple[str, Callable[[], None]]]]
        ] = None,
        more_items: Optional[list[tuple[str, Callable[[], None]]]] = None,
    ):
        self.widget = widget
        self.pysaic_config = pysaic_config
        self.identity_lookup = identity_lookup
        self.on_filter_author = on_filter_author
        self.extra_items = extra_items
        # always at the bottom of the menu, e.g. "Export chat…"
        self.more_items = more_items or []
        self.tooltip = AuthorToolTip(widget, pysaic_config, self)
        widget.tag_bind(AUTHOR_TAG, "<Enter>", self.tooltip.showtip)
        widget.tag_bind(AUTHOR_TAG, "<Motion>", self.tooltip.showtip)
        widget.tag_bind(AUTHOR_TAG, "<Leave>", self._hide_tip)
        widget.bind("<Button-3>", self.show_menu, add="+")
        self.menu: Optional[Menu] = None

    def _hide_tip(self, _event=None):
        self.tooltip.hidetip()

    def identity_info(self, ref: MessageRef) -> Optional[IdentityInfo]:
        nick = ref.nick
        if not nick:
            return None
        username = host = None
        if ref.identity:
            _, username, host = ref.identity
        try:
            return self.identity_lookup(nick, username, host)
        except Exception:
            logger.exception("Could not look up %r", nick)
            return None

    def _copy(self, text: str):
        self.widget.clipboard_clear()
        self.widget.clipboard_append(text)

    def _selected_text(self) -> str:
        try:
            return self.widget.get("sel.first", "sel.last")
        except TclError:
            return ""

    def build_menu(self, ref: Optional[MessageRef]) -> Menu:
        colors = self.pysaic_config.colors
        menu = Menu(
            self.widget,
            tearoff=0,
            background=colors.background.app,
            foreground=colors.content.text,
            activebackground=colors.background.active_background,
            activeforeground=colors.background.active_foreground,
        )
        selected = self._selected_text()
        if selected:
            menu.add_command(
                label="Copy", command=lambda: self._copy(selected)
            )
        if ref is not None:
            self._add_message_items(menu, ref)
        if self.more_items:
            if menu.index("end") is not None:
                menu.add_separator()
            for label, command in self.more_items:
                menu.add_command(label=label, command=command)
        return menu

    def _add_message_items(self, menu: Menu, ref: MessageRef):
        if self.extra_items is not None:
            for label, command in self.extra_items(ref):
                menu.add_command(label=label, command=command)
        menu.add_command(
            label="Copy with timestamp",
            command=lambda: self._copy(ref.with_timestamp()),
        )
        identity = None
        if ref.author:
            identity = identity_text(ref, self.identity_info(ref))
        menu.add_command(
            label="Copy IRC identity",
            command=lambda: self._copy(identity),
            state="normal" if identity else "disabled",
        )
        if self.on_filter_author is not None:
            menu.add_command(
                label="Filter history by this author",
                command=lambda: self.on_filter_author(ref.author),
                state="normal" if ref.author else "disabled",
            )

    def show_menu(self, event):
        self._hide_tip()
        try:
            index = self.widget.index(f"@{event.x},{event.y}")
            ref = message_at(self.widget, index)
        except TclError:
            return
        if self.menu is not None:
            self.menu.destroy()
        self.menu = self.build_menu(ref)
        if self.menu.index("end") is None:
            return
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()
