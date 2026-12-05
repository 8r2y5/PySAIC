import sqlite3
import time
from typing import Optional

from pysaic.history.types import HistoryRow

SECONDS_PER_DAY = 24 * 60 * 60

_ROW_COLUMNS = """
    m.id, m.timestamp, m.server, m.channel, m.msg_type, m.content,
    m.faction, m.display_name, m.hidden, m.user_id,
    u.nick, u.username, u.host, u.hits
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
        nick=record["nick"],
        username=record["username"],
        host=record["host"],
        hits=record["hits"],
    )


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
    ) -> int:
        return self.connection.execute(
            """
            INSERT INTO messages (
                timestamp, server, channel, user_id, faction, msg_type,
                content, display_name, hidden
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
