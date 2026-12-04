from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Optional


class MessageType(StrEnum):
    chat = "chat"
    pm = "pm"
    death = "death"
    travel = "travel"
    system = "system"


# Options -> Gameplay -> Chat history. 0 keeps everything.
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

    @property
    def author(self) -> Optional[str]:
        """Name shown in the chat (death reports show the reporter)."""
        return self.display_name or self.nick

    @property
    def created_at(self) -> datetime:
        """Local time, like the live chat shows."""
        return datetime.fromtimestamp(self.timestamp)
