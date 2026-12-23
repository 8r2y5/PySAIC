from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Optional


class MessageType(StrEnum):
    chat = "chat"
    pm = "pm"
    death = "death"
    travel = "travel"
    system = "system"


# Options -> Chat history. 0 keeps everything.
RETENTION_CHOICES = {
    "Forever": 0,
    "30 days": 30,
    "90 days": 90,
    "180 days": 180,
}
DEFAULT_RETENTION_DAYS = 0

# messages shown when the app starts or a private chat tab opens
INITIAL_MESSAGES_DEFAULT = 100
INITIAL_MESSAGES_MIN = 50
INITIAL_MESSAGES_MAX = 200


def clamp_initial_messages(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        return INITIAL_MESSAGES_DEFAULT
    return max(INITIAL_MESSAGES_MIN, min(INITIAL_MESSAGES_MAX, value))


def clamp_retention_days(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        return DEFAULT_RETENTION_DAYS
    if value in RETENTION_CHOICES.values():
        return value
    return DEFAULT_RETENTION_DAYS


@dataclass
class HistoryRow:
    """One stored message with the identity of whoever sent it."""

    id: int
    timestamp: int
    server: str
    channel: str
    msg_type: str
    content: str
    faction: Optional[str] = None
    display_name: Optional[str] = None
    hidden: bool = False
    user_id: Optional[int] = None
    nick: Optional[str] = None
    username: Optional[str] = None
    host: Optional[str] = None
    hits: Optional[int] = None
    # RankEnum / ReputationEnum value the author had then, None if unknown
    rank: Optional[str] = None
    reputation: Optional[str] = None
    # most hits of any other user@host seen with the same nick
    other_hits: Optional[int] = None
    # private messages: the faction the other side of the conversation
    # had then (from their nearest message in the same conversation)
    target_faction: Optional[str] = None

    @property
    def author(self) -> Optional[str]:
        """Name shown in the chat (death reports show the reporter)."""
        return self.display_name or self.nick

    @property
    def created_at(self) -> datetime:
        """Local time, like the live chat shows."""
        return datetime.fromtimestamp(self.timestamp)

    @property
    def identity(self) -> Optional[tuple[str, str, str]]:
        """(nick, user, host) when the full IRC address is known."""
        if self.nick and self.username and self.host:
            return self.nick, self.username, self.host
        return None


# A nick's usual address is the one with the most hits. A message from
# another address that was hardly ever seen, while the usual one was seen
# a lot, may be someone borrowing the nick.
UNRECOGNISED_HOST_MAX_HITS = 5
KNOWN_HOST_MIN_HITS = 20


def is_unrecognised_host(
    hits: Optional[int], other_hits: Optional[int]
) -> bool:
    if hits is None or other_hits is None:
        return False
    return (
        hits < UNRECOGNISED_HOST_MAX_HITS and other_hits >= KNOWN_HOST_MIN_HITS
    )


def compact_hits(hits: Optional[int]) -> str:
    """1 hit, 950 hits, 1.4k hits, 2.1M hits."""
    hits = int(hits or 0)
    if hits == 1:
        return "1 hit"
    if hits < 1000:
        return f"{hits} hits"
    for divisor, suffix in ((1_000_000, "M"), (1000, "k")):
        if hits >= divisor:
            value = f"{hits / divisor:.1f}".removesuffix(".0")
            if hits < divisor * 10 or suffix == "M":
                return f"{value}{suffix} hits"
            return f"{hits // divisor}{suffix} hits"
    return f"{hits} hits"


# kinds of messages behind the "Death/travel events" search toggle
EVENT_TYPES = (MessageType.death, MessageType.travel, MessageType.system)


@dataclass
class SearchFilter:
    """What the history search panel (and later the export) asks for."""

    text: str = ""
    author: str = ""
    faction: Optional[str] = None  # FactionsEnum name, None = all
    date_from: Optional[date] = None
    date_to: Optional[date] = None  # inclusive
    channel: Optional[str] = None  # None = all channels
    include_events: bool = True
    include_hidden: bool = False

    @property
    def is_empty(self) -> bool:
        """Nothing to search for yet (toggles alone don't count)."""
        return not (
            self.text.strip()
            or self.author.strip()
            or self.faction
            or self.date_from
            or self.date_to
        )


@dataclass
class IdentityInfo:
    """One nick!user@host and how it compares to the nick's usual one."""

    nick: str
    username: str
    host: str
    hits: int
    primary_username: str
    primary_host: str
    primary_hits: int

    @property
    def address(self) -> str:
        return f"{self.nick}!{self.username}@{self.host}"

    @property
    def is_primary(self) -> bool:
        return (self.username, self.host) == (
            self.primary_username,
            self.primary_host,
        )

    @property
    def unrecognised(self) -> bool:
        return not self.is_primary and is_unrecognised_host(
            self.hits, self.primary_hits
        )


@dataclass
class AuthorSuggestion:
    nick: str
    username: str
    host: str
    hits: int
    # how many addresses this nick was seen with
    address_count: int

    @property
    def label(self) -> str:
        if self.address_count > 1 and self.host:
            return f"{self.nick}  {self.username}@{self.host} · {compact_hits(self.hits)}"
        return self.nick
