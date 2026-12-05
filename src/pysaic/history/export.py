"""
Turning chat history into .txt and .md files.

Both the messages loaded in a chat tab and messages read from the
database become ExportEntry objects first, so the two formats only know
one shape.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable, Optional

from pysaic.history.types import HistoryRow, MessageType, SearchFilter

TXT = "txt"
MD = "md"
FORMATS = (TXT, MD)
_MARKDOWN_SPECIAL = "\\`*_[]<>#|~"


@dataclass
class ExportEntry:
    created_at: datetime
    text: str
    # "Wolf", or "Wolf -> Fox" for a private message; None for notices
    author: Optional[str] = None
    faction: Optional[str] = None
    # "user@host" when known
    address: Optional[str] = None


def faction_label(name: Optional[str]) -> Optional[str]:
    """ "Clear Sky", not "Clear_Sky"."""
    return name.replace("_", " ") if name else None


def entry_from_row(row: HistoryRow, own_nick: str) -> ExportEntry:
    author = row.author
    if author and row.msg_type == MessageType.pm:
        sent_by_us = bool(own_nick) and row.nick == own_nick
        target = row.channel if sent_by_us else own_nick
        if target:
            author = f"{author} -> {target}"
    address = None
    if row.identity:
        address = f"{row.username}@{row.host}"
    return ExportEntry(
        created_at=row.created_at,
        text=row.content or "",
        author=author,
        faction=faction_label(row.faction) if author else None,
        address=address,
    )


def entry_from_line(
    day: date,
    time: str,
    text: str,
    author: Optional[str],
    faction: Optional[str],
    identity: Optional[tuple[str, str, str]],
) -> ExportEntry:
    """A line read back from a chat tab ("Wolf: hello" after the time)."""
    hour, minute, second = (int(part) for part in time.split(":"))
    created_at = datetime(day.year, day.month, day.day, hour, minute, second)
    shown_author = None
    message = text
    if author:
        head, separator, rest = text.partition(": ")
        if separator:
            shown_author, message = head, rest
        else:
            shown_author = author
    address = None
    if identity:
        _, username, host = identity
        address = f"{username}@{host}"
    return ExportEntry(
        created_at=created_at,
        text=message,
        author=shown_author,
        faction=faction_label(faction) if shown_author else None,
        address=address,
    )


# plain text


def txt_line(entry: ExportEntry, include_address: bool) -> str:
    """[YYYY-MM-DD HH:MM:SS] [Faction] Author (user@host): Message"""
    parts = [f"[{entry.created_at:%Y-%m-%d %H:%M:%S}]"]
    if entry.author:
        if entry.faction:
            parts.append(f"[{entry.faction}]")
        author = entry.author
        if include_address and entry.address:
            author = f"{author} ({entry.address})"
        parts.append(f"{author}: {entry.text}")
    else:
        parts.append(entry.text)
    return " ".join(parts)


def to_txt(entries: Iterable[ExportEntry], include_address: bool) -> str:
    return "".join(
        txt_line(entry, include_address) + "\n" for entry in entries
    )


# markdown


def escape_markdown(text: str) -> str:
    return "".join(
        f"\\{character}" if character in _MARKDOWN_SPECIAL else character
        for character in text
    )


def md_line(entry: ExportEntry, include_address: bool) -> str:
    parts = [f"- **{entry.created_at:%H:%M:%S}**"]
    if entry.author:
        if entry.faction:
            parts.append(f"\\[{escape_markdown(entry.faction)}\\]")
        author = f"**{escape_markdown(entry.author)}**"
        if include_address and entry.address:
            author = f"{author} (`{entry.address}`)"
        parts.append(f"{author}: {escape_markdown(entry.text)}")
    else:
        parts.append(f"*{escape_markdown(entry.text)}*")
    return " ".join(parts)


def to_md(
    entries: Iterable[ExportEntry],
    include_address: bool,
    summary: list[str],
    title: str = "PySAIC chat export",
) -> str:
    """A header with what was exported, then one heading per day."""
    entries = list(entries)
    lines = [f"# {title}", ""]
    lines += [f"- {escape_markdown(item)}" for item in summary]
    lines.append(f"- Messages: {len(entries)}")
    if entries:
        first = entries[0].created_at
        last = entries[-1].created_at
        lines.append(
            f"- Covers: {first:%Y-%m-%d %H:%M} to {last:%Y-%m-%d %H:%M}"
        )
    current_day = None
    for entry in entries:
        day = entry.created_at.date()
        if day != current_day:
            lines += ["", f"### {day:%Y-%m-%d}", ""]
            current_day = day
        lines.append(md_line(entry, include_address))
    return "\n".join(lines) + "\n"


def render(
    entries: Iterable[ExportEntry],
    export_format: str,
    include_address: bool,
    summary: list[str],
) -> str:
    if export_format == MD:
        return to_md(entries, include_address, summary)
    return to_txt(entries, include_address)


# describing what was exported


def describe_filter(search: SearchFilter) -> list[str]:
    """Header lines for a Markdown export of filtered history."""
    lines = []
    if search.date_from or search.date_to:
        start = f"{search.date_from:%Y-%m-%d}" if search.date_from else "start"
        end = f"{search.date_to:%Y-%m-%d}" if search.date_to else "today"
        lines.append(f"Dates: {start} to {end}")
    if search.text.strip():
        lines.append(f"Text contains: {search.text.strip()}")
    if search.author.strip():
        lines.append(f"Author: {search.author.strip()}")
    if search.faction:
        lines.append(f"Faction: {faction_label(search.faction)}")
    lines.append(f"Channel: {search.channel or 'all channels'}")
    lines.append(
        "Deaths, travels and notices: "
        + ("included" if search.include_events else "left out")
    )
    lines.append(
        "Blocked users and words: "
        + ("included" if search.include_hidden else "left out")
    )
    return lines


def default_file_name(
    export_format: str, now: Optional[datetime] = None
) -> str:
    now = now or datetime.now()
    return f"pysaic-chat-{now:%Y-%m-%d-%H%M}.{export_format}"
