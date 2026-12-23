import sqlite3
import time
from datetime import date, datetime, timedelta
from typing import Optional

from pysaic.history.types import (
    EVENT_TYPES,
    AuthorSuggestion,
    HistoryRow,
    IdentityInfo,
    MessageType,
    SearchFilter,
)

SECONDS_PER_DAY = 24 * 60 * 60

_ROW_COLUMNS = """
    m.id, m.timestamp, m.server, m.channel, m.msg_type, m.content,
    m.faction, m.display_name, m.hidden, m.user_id, m.rank, m.reputation,
    u.nick, u.username, u.host, u.hits,
    (
        SELECT MAX(o.hits) FROM users o
        WHERE o.server = u.server AND o.nick = u.nick AND o.id != u.id
    ) AS other_hits,
    CASE WHEN m.msg_type = 'pm' THEN COALESCE(
        (
            SELECT partner.faction
            FROM messages partner
            JOIN users partner_user ON partner_user.id = partner.user_id
            WHERE partner.server = m.server
              AND partner.channel = m.channel
              AND partner.msg_type = 'pm'
              AND partner.faction IS NOT NULL
              AND casefold(partner_user.nick) != casefold(u.nick)
              AND partner.timestamp <= m.timestamp
            ORDER BY partner.timestamp DESC, partner.id DESC
            LIMIT 1
        ),
        (
            SELECT partner.faction
            FROM messages partner
            JOIN users partner_user ON partner_user.id = partner.user_id
            WHERE partner.server = m.server
              AND partner.channel = m.channel
              AND partner.msg_type = 'pm'
              AND partner.faction IS NOT NULL
              AND casefold(partner_user.nick) != casefold(u.nick)
              AND partner.timestamp > m.timestamp
            ORDER BY partner.timestamp ASC, partner.id ASC
            LIMIT 1
        )
    ) END AS target_faction
"""


def _now() -> int:
    return int(time.time())


def _to_row(record: sqlite3.Row) -> HistoryRow:
    return HistoryRow(
        id=record["id"],
        timestamp=record["timestamp"],
        server=record["server"],
        channel=record["channel"],
        msg_type=record["msg_type"],
        content=record["content"],
        faction=record["faction"],
        display_name=record["display_name"],
        hidden=bool(record["hidden"]),
        user_id=record["user_id"],
        rank=record["rank"],
        reputation=record["reputation"],
        nick=record["nick"],
        username=record["username"],
        host=record["host"],
        hits=record["hits"],
        other_hits=record["other_hits"],
        target_faction=record["target_faction"],
    )


def _like_pattern(text: str) -> str:
    """Substring pattern for LIKE ... ESCAPE '\\', casefolded."""
    escaped = (
        text.casefold()
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    return f"%{escaped}%"


def _day_start(day: date) -> int:
    """Local midnight, as a Unix timestamp."""
    return int(datetime(day.year, day.month, day.day).timestamp())


def normalize_channel(channel: str) -> str:
    # IRC channel names and nicks don't care about case
    return (channel or "").lower()


class HistoryRepository:
    """All SQL for the chat history. One instance per IRC server."""

    def __init__(self, connection: sqlite3.Connection, server: str):
        self.connection = connection
        self.server = server

    # identities

    def touch_identity(
        self, nick: str, username: str, host: str, now: Optional[int] = None
    ) -> int:
        """Count one more event for nick!username@host; returns its id."""
        now = _now() if now is None else now
        return self.connection.execute(
            """
            INSERT INTO users
                (server, nick, username, host, hits, first_seen, last_seen)
            VALUES (?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT (server, nick, username, host) DO UPDATE SET
                hits = hits + 1,
                last_seen = excluded.last_seen
            RETURNING id
            """,
            (self.server, nick, username, host, now, now),
        ).fetchone()[0]

    def find_identity(
        self, nick: str, username: Optional[str], host: Optional[str]
    ) -> Optional[int]:
        """
        Id of the identity a message belongs to, without counting a hit.
        Without a known user@host, the nick's most used one.
        """
        if username and host:
            record = self.connection.execute(
                "SELECT id FROM users "
                "WHERE server = ? AND nick = ? AND username = ? AND host = ?",
                (self.server, nick, username, host),
            ).fetchone()
            if record:
                return record[0]
        record = self.connection.execute(
            "SELECT id FROM users WHERE server = ? AND nick = ? "
            "ORDER BY hits DESC, last_seen DESC LIMIT 1",
            (self.server, nick),
        ).fetchone()
        return record[0] if record else None

    def identity_for_message(
        self, nick: str, username: Optional[str], host: Optional[str]
    ) -> int:
        user_id = self.find_identity(nick, username, host)
        if user_id is not None:
            return user_id
        # never seen on IRC (e.g. our own messages before our JOIN came
        # back): keep the nick with an unknown address and no hits
        now = _now()
        return self.connection.execute(
            """
            INSERT INTO users
                (server, nick, username, host, hits, first_seen, last_seen)
            VALUES (?, ?, ?, ?, 0, ?, ?)
            ON CONFLICT (server, nick, username, host) DO UPDATE SET
                last_seen = excluded.last_seen
            RETURNING id
            """,
            (self.server, nick, username or "", host or "", now, now),
        ).fetchone()[0]

    def identities(self, nick: str) -> list[sqlite3.Row]:
        """Every user@host seen with this nick, most used first."""
        return self.connection.execute(
            "SELECT * FROM users WHERE server = ? AND nick = ? "
            "ORDER BY hits DESC, last_seen DESC",
            (self.server, nick),
        ).fetchall()

    def known_identities(self, limit: int) -> list[tuple[str, str, str, int]]:
        """
        (nick, username, host, hits) of every nick!user@host seen, most
        recently seen first.
        """
        return [
            tuple(record)
            for record in self.connection.execute(
                "SELECT nick, username, host, hits FROM users "
                "WHERE server = ? AND host != '' "
                "ORDER BY last_seen DESC, id DESC LIMIT ?",
                (self.server, int(limit)),
            ).fetchall()
        ]

    # messages

    def insert_message(
        self,
        channel: str,
        msg_type: str,
        content: str,
        timestamp: Optional[int] = None,
        user_id: Optional[int] = None,
        faction: Optional[str] = None,
        display_name: Optional[str] = None,
        hidden: bool = False,
        rank: Optional[str] = None,
        reputation: Optional[str] = None,
    ) -> int:
        return self.connection.execute(
            """
            INSERT INTO messages (
                timestamp, server, channel, user_id, faction, msg_type,
                content, display_name, hidden, rank, reputation
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _now() if timestamp is None else int(timestamp),
                self.server,
                normalize_channel(channel),
                user_id,
                faction,
                str(msg_type),
                content,
                display_name,
                int(bool(hidden)),
                rank,
                reputation,
            ),
        ).lastrowid

    def recent(self, channel: str, limit: int) -> list[HistoryRow]:
        """The newest `limit` visible messages, oldest first."""
        return self.older_than(channel, None, limit)

    def older_than(
        self, channel: str, before_id: Optional[int], limit: int
    ) -> list[HistoryRow]:
        """
        `limit` visible messages before the message `before_id` (or the
        newest ones), oldest first, ready to be shown top to bottom.
        """
        params: list = [self.server, normalize_channel(channel)]
        before = ""
        if before_id is not None:
            before = "AND m.id < ?"
            params.append(before_id)
        params.append(int(limit))
        records = self.connection.execute(
            f"""
            SELECT {_ROW_COLUMNS}
            FROM messages m LEFT JOIN users u ON u.id = m.user_id
            WHERE m.server = ? AND m.channel = ? AND m.hidden = 0 {before}
            ORDER BY m.timestamp DESC, m.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [_to_row(record) for record in reversed(records)]

    def recent_for_game(self, channel: str, limit: int) -> list[HistoryRow]:
        """
        The newest `limit` visible messages the in-game chat shows, oldest
        first: the channel's chat (no app notices) and all private messages.
        """
        records = self.connection.execute(
            f"""
            SELECT {_ROW_COLUMNS}
            FROM messages m LEFT JOIN users u ON u.id = m.user_id
            WHERE m.server = ? AND m.hidden = 0
              AND (m.msg_type = ? OR (m.channel = ? AND m.msg_type != ?))
            ORDER BY m.timestamp DESC, m.id DESC
            LIMIT ?
            """,
            (
                self.server,
                str(MessageType.pm),
                normalize_channel(channel),
                str(MessageType.system),
                int(limit),
            ),
        ).fetchall()
        return [_to_row(record) for record in reversed(records)]

    def next_message_id(self) -> int:
        """ID the next stored message will get (or a bit lower)."""
        record = self.connection.execute(
            "SELECT MAX(id) FROM messages"
        ).fetchone()
        return (record[0] or 0) + 1

    def count_messages(self) -> int:
        return self.connection.execute(
            "SELECT COUNT(*) FROM messages"
        ).fetchone()[0]

    def newer_than(
        self, channel: str, after_id: int, limit: int
    ) -> list[HistoryRow]:
        """`limit` visible messages after the message `after_id`, oldest
        first (scrolling down out of an old stretch of history)."""
        records = self.connection.execute(
            f"""
            SELECT {_ROW_COLUMNS}
            FROM messages m LEFT JOIN users u ON u.id = m.user_id
            WHERE m.server = ? AND m.channel = ? AND m.hidden = 0
              AND m.id > ?
            ORDER BY m.timestamp ASC, m.id ASC
            LIMIT ?
            """,
            (self.server, normalize_channel(channel), after_id, int(limit)),
        ).fetchall()
        return [_to_row(record) for record in records]

    def message(self, message_id: int) -> Optional[HistoryRow]:
        record = self.connection.execute(
            f"""
            SELECT {_ROW_COLUMNS}
            FROM messages m LEFT JOIN users u ON u.id = m.user_id
            WHERE m.id = ?
            """,
            (message_id,),
        ).fetchone()
        return _to_row(record) if record else None

    def context(self, message_id: int, around: int) -> list[HistoryRow]:
        """
        The message with `around` visible messages before and after it in
        the same channel, oldest first. Empty if the message is gone.
        """
        target = self.message(message_id)
        if target is None:
            return []
        older = self.older_than(target.channel, message_id, around)
        newer = self.newer_than(target.channel, message_id, around)
        return older + [target] + newer

    # search

    def _search_where(self, search: SearchFilter) -> tuple[str, list]:
        """WHERE clause (and its parameters) for a SearchFilter."""
        conditions = ["m.server = ?"]
        params: list = [self.server]
        if search.channel:
            conditions.append("m.channel = ?")
            params.append(normalize_channel(search.channel))
        if search.text.strip():
            conditions.append("casefold(m.content) LIKE ? ESCAPE '\\'")
            params.append(_like_pattern(search.text.strip()))
        if search.author.strip():
            author = search.author.strip().casefold()
            conditions.append(
                "(casefold(u.nick) = ? OR casefold(m.display_name) = ?)"
            )
            params += [author, author]
        if search.faction:
            conditions.append("m.faction = ?")
            params.append(search.faction)
        if search.date_from:
            conditions.append("m.timestamp >= ?")
            params.append(_day_start(search.date_from))
        if search.date_to:
            conditions.append("m.timestamp < ?")
            params.append(_day_start(search.date_to + timedelta(days=1)))
        if not search.include_events:
            conditions.append(
                f"m.msg_type NOT IN ({', '.join('?' * len(EVENT_TYPES))})"
            )
            params += [str(kind) for kind in EVENT_TYPES]
        if not search.include_hidden:
            conditions.append("m.hidden = 0")
        return " AND ".join(conditions), params

    def search(self, search: SearchFilter, limit: int) -> list[HistoryRow]:
        """Matching messages, newest first."""
        where, params = self._search_where(search)
        records = self.connection.execute(
            f"""
            SELECT {_ROW_COLUMNS}
            FROM messages m LEFT JOIN users u ON u.id = m.user_id
            WHERE {where}
            ORDER BY m.timestamp DESC, m.id DESC
            LIMIT ?
            """,
            params + [int(limit)],
        ).fetchall()
        return [_to_row(record) for record in records]

    def export_rows(self, search: SearchFilter) -> list[HistoryRow]:
        """Every matching message, oldest first (no limit)."""
        where, params = self._search_where(search)
        records = self.connection.execute(
            f"""
            SELECT {_ROW_COLUMNS}
            FROM messages m LEFT JOIN users u ON u.id = m.user_id
            WHERE {where}
            ORDER BY m.timestamp ASC, m.id ASC
            """,
            params,
        ).fetchall()
        return [_to_row(record) for record in records]

    def author_suggestions(
        self, prefix: str, limit: int
    ) -> list[AuthorSuggestion]:
        """
        Nicks starting with `prefix` (any case), an exact match first, each
        address of a nick on its own row, most used first.
        """
        prefix = prefix.strip()
        if not prefix:
            return []
        pattern = _like_pattern(prefix)[1:]  # "starts with", not "contains"
        records = self.connection.execute(
            """
            SELECT u.nick, u.username, u.host, u.hits,
                (
                    SELECT COUNT(*) FROM users o
                    WHERE o.server = u.server AND o.nick = u.nick
                      AND o.host != ''
                ) AS address_count
            FROM users u
            WHERE u.server = ? AND casefold(u.nick) LIKE ? ESCAPE '\\'
            ORDER BY casefold(u.nick) = ? DESC, casefold(u.nick),
                u.hits DESC
            LIMIT ?
            """,
            (self.server, pattern, prefix.casefold(), int(limit)),
        ).fetchall()
        suggestions = []
        seen_single = set()
        for record in records:
            suggestion = AuthorSuggestion(
                nick=record["nick"],
                username=record["username"],
                host=record["host"],
                hits=record["hits"],
                address_count=record["address_count"],
            )
            # a nick with one known address is listed once
            if suggestion.address_count <= 1 or not suggestion.host:
                if suggestion.nick in seen_single:
                    continue
                seen_single.add(suggestion.nick)
            suggestions.append(suggestion)
        return suggestions

    def identity_info(
        self,
        nick: str,
        username: Optional[str] = None,
        host: Optional[str] = None,
    ) -> Optional[IdentityInfo]:
        """
        Hits of nick!username@host next to the nick's most used address.
        Without username/host, the most used address itself.
        """
        known = [row for row in self.identities(nick) if row["host"]]
        if not known:
            return None
        primary = known[0]
        current = primary
        if username and host:
            current = next(
                (
                    row
                    for row in known
                    if row["username"] == username and row["host"] == host
                ),
                None,
            )
            if current is None:
                # not stored yet: never seen before
                return IdentityInfo(
                    nick=nick,
                    username=username,
                    host=host,
                    hits=0,
                    primary_username=primary["username"],
                    primary_host=primary["host"],
                    primary_hits=primary["hits"],
                )
        return IdentityInfo(
            nick=nick,
            username=current["username"],
            host=current["host"],
            hits=current["hits"],
            primary_username=primary["username"],
            primary_host=primary["host"],
            primary_hits=primary["hits"],
        )

    # clean up

    def prune(self, retention_days: int, now: Optional[int] = None) -> int:
        """
        Delete messages older than retention_days (0 keeps everything) and
        identities that have no messages left and weren't seen since then.
        Returns how many messages were deleted.
        """
        if not retention_days or retention_days <= 0:
            return 0
        now = _now() if now is None else now
        cutoff = now - int(retention_days) * SECONDS_PER_DAY
        deleted = self.connection.execute(
            "DELETE FROM messages WHERE timestamp < ?", (cutoff,)
        ).rowcount
        # identities still seen recently stay: they tell real players
        # from someone borrowing their nick
        self.connection.execute(
            """
            DELETE FROM users
            WHERE last_seen < ?
              AND NOT EXISTS (
                  SELECT 1 FROM messages m WHERE m.user_id = users.id
              )
            """,
            (cutoff,),
        )
        return deleted

    def clear(self):
        """Forget all messages and identities (all servers)."""
        self.connection.execute("BEGIN")
        try:
            self.connection.execute("DELETE FROM messages")
            self.connection.execute("DELETE FROM users")
            self.connection.execute("COMMIT")
        except Exception:
            self.connection.execute("ROLLBACK")
            raise
        self.connection.execute("VACUUM")
