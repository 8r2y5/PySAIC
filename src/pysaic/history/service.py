import logging
import sqlite3
from datetime import datetime
from enum import Enum
from functools import wraps
from pathlib import Path
from typing import Any, Optional

from pysaic.history.db import checkpoint, storage_size_bytes
from pysaic.history.migrations import delete_backups, open_and_migrate
from pysaic.history.repository import HistoryRepository
from pysaic.history.types import (
    AuthorSuggestion,
    HistoryRow,
    IdentityInfo,
    MessageType,
    SearchFilter,
)

logger = logging.getLogger(__name__)


def _never_breaks_chat(default: Any = None):
    """History problems are logged; chat goes on without them."""

    def decorator(method):
        @wraps(method)
        def wrapper(self, *args, **kwargs):
            if self.repository is None:
                return default() if callable(default) else default
            try:
                return method(self, *args, **kwargs)
            except (sqlite3.Error, ValueError):
                logger.exception("Chat history: %s failed", method.__name__)
                return default() if callable(default) else default

        return wrapper

    return decorator


def _faction_name(faction) -> Optional[str]:
    if faction is None or faction == "":
        return None
    if isinstance(faction, Enum):
        return faction.name
    return str(faction)


def _standing(value) -> Optional[str]:
    """Rank or reputation as stored; None while we don't know it."""
    if value is None or str(value).lower() == "unknown":
        return None
    return str(value)


def _timestamp(created_at: Optional[datetime]) -> Optional[int]:
    if created_at is None:
        return None
    # naive datetimes are local time, like datetime.now() in the app
    return int(created_at.timestamp())


class ChatHistory:
    """
    What the rest of the app talks to. Without a database (tests, or a
    disabled history) every call does nothing.
    """

    def __init__(
        self,
        connection: Optional[sqlite3.Connection] = None,
        server: str = "",
        unavailable_reason: Optional[str] = None,
        path: Optional[Path] = None,
    ):
        self.connection = connection
        # history file on disk, used to tell how much space it takes
        self.path = path
        self.repository = (
            HistoryRepository(connection, server) if connection else None
        )
        # set when the file couldn't be used and history lives in memory
        self.unavailable_reason = unavailable_reason

    @classmethod
    def open(cls, path: Path, server: str) -> "ChatHistory":
        connection, reason = open_and_migrate(path)
        return cls(connection, server, unavailable_reason=reason, path=path)

    @property
    def enabled(self) -> bool:
        return self.repository is not None

    @staticmethod
    def _address(
        irc_user,
    ) -> tuple[Optional[str], Optional[str], Optional[str]]:
        if irc_user is None:
            return None, None, None
        if isinstance(irc_user, str):
            return irc_user, None, None
        return (
            getattr(irc_user, "nick", None),
            getattr(irc_user, "user", None),
            getattr(irc_user, "host", None),
        )

    @_never_breaks_chat()
    def touch(self, irc_user, nick: Optional[str] = None) -> Optional[int]:
        """
        One more IRC event (message, join, part, quit, nick change) from
        this nick!user@host. `nick` overrides the nick (used for the new
        nick of a NICK change). Ignored without a full address.
        """
        user_nick, username, host = self._address(irc_user)
        nick = nick or user_nick
        if not (nick and username and host):
            return None
        return self.repository.touch_identity(nick, username, host)

    def nick_changed(self, irc_user, new_nick: str):
        """Both nicks belong to the same user@host."""
        self.touch(irc_user)
        self.touch(irc_user, nick=new_nick)

    @_never_breaks_chat()
    def record(
        self,
        channel: str,
        msg_type: MessageType,
        content: str,
        author=None,
        faction=None,
        display_name: Optional[str] = None,
        hidden: bool = False,
        created_at: Optional[datetime] = None,
        chat_user=None,
    ) -> Optional[int]:
        """
        Store a message. `author` is an IrcUser or a nick (None for app
        notices), `chat_user` their ChatUser, if known, whose rank and
        reputation are kept. Returns the new message id.
        """
        if not channel:
            return None
        nick, username, host = self._address(author)
        user_id = (
            self.repository.identity_for_message(nick, username, host)
            if nick
            else None
        )
        return self.repository.insert_message(
            channel=channel,
            msg_type=msg_type,
            content=content or "",
            timestamp=_timestamp(created_at),
            user_id=user_id,
            faction=_faction_name(faction),
            display_name=(
                display_name if display_name and display_name != nick else None
            ),
            hidden=hidden,
            rank=_standing(getattr(chat_user, "rank", None)),
            reputation=_standing(getattr(chat_user, "reputation", None)),
        )

    @_never_breaks_chat(default=list)
    def recent(self, channel: str, limit: int) -> list[HistoryRow]:
        return self.repository.recent(channel, limit)

    @_never_breaks_chat(default=list)
    def recent_for_game(self, channel: str, limit: int) -> list[HistoryRow]:
        return self.repository.recent_for_game(channel, limit)

    @_never_breaks_chat(default=list)
    def older_than(
        self, channel: str, before_id: Optional[int], limit: int
    ) -> list[HistoryRow]:
        return self.repository.older_than(channel, before_id, limit)

    @_never_breaks_chat(default=list)
    def newer_than(
        self, channel: str, after_id: int, limit: int
    ) -> list[HistoryRow]:
        return self.repository.newer_than(channel, after_id, limit)

    @_never_breaks_chat(default=list)
    def context(self, message_id: int, around: int) -> list[HistoryRow]:
        return self.repository.context(message_id, around)

    @_never_breaks_chat(default=list)
    def search(self, search: SearchFilter, limit: int) -> list[HistoryRow]:
        return self.repository.search(search, limit)

    @_never_breaks_chat(default=list)
    def export_rows(self, search: SearchFilter) -> list[HistoryRow]:
        return self.repository.export_rows(search)

    @_never_breaks_chat(default=list)
    def author_suggestions(
        self, prefix: str, limit: int = 8
    ) -> list[AuthorSuggestion]:
        return self.repository.author_suggestions(prefix, limit)

    @_never_breaks_chat()
    def identity_info(
        self,
        nick: str,
        username: Optional[str] = None,
        host: Optional[str] = None,
    ) -> Optional[IdentityInfo]:
        return self.repository.identity_info(nick, username, host)

    @_never_breaks_chat(default=list)
    def known_identities(
        self, limit: int = 5000
    ) -> list[tuple[str, str, str, int]]:
        return self.repository.known_identities(limit)

    def identity_of(self, irc_user) -> Optional[tuple[str, str, str]]:
        """(nick, user, host) of an IrcUser when the address is complete."""
        nick, username, host = self._address(irc_user)
        if nick and username and host:
            return nick, username, host
        return None

    @_never_breaks_chat()
    def next_message_id(self) -> Optional[int]:
        """
        Messages stored from now on get this id or higher; scrolling up
        from a tab that showed no history starts below it.
        """
        return self.repository.next_message_id()

    @_never_breaks_chat(default=0)
    def prune(self, retention_days: int) -> int:
        deleted = self.repository.prune(retention_days)
        if deleted:
            logger.info(
                "Chat history: removed %s messages older than %s days",
                deleted,
                retention_days,
            )
        return deleted

    @_never_breaks_chat(default=False)
    def clear(self) -> bool:
        self.repository.clear()
        # VACUUM wrote the whole database into the -wal file
        checkpoint(self.connection)
        if self.path is not None:
            # copies made before an upgrade hold the same messages
            try:
                delete_backups(self.path)
            except OSError:
                logger.exception("Could not delete old chat history copy")
        logger.info("Chat history cleared")
        return True

    @_never_breaks_chat(default=False)
    def compact(self) -> bool:
        """
        Fold the -wal journal into the database file, e.g. what a session
        that crashed or was killed left behind.
        """
        return checkpoint(self.connection)

    def storage_size(self) -> int:
        """Bytes the history file and its journal take on disk."""
        if self.path is None:
            return 0
        return storage_size_bytes(self.path)

    def close(self):
        if self.connection is None:
            return
        try:
            checkpoint(self.connection)
        except sqlite3.Error:
            logger.exception("Chat history: checkpoint before close failed")
        try:
            self.connection.close()
        except sqlite3.Error:
            logger.exception("Chat history: close failed")
        self.connection = None
        self.repository = None
