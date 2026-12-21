import pytest

from pysaic.history.migrations import open_and_migrate
from pysaic.history.repository import SECONDS_PER_DAY, HistoryRepository


@pytest.fixture()
def repo(tmp_path):
    connection, _ = open_and_migrate(tmp_path / "history.db")
    yield HistoryRepository(connection, "irc.example.org")
    connection.close()


def test_touch_identity_counts_hits_per_exact_address(repo):
    first = repo.touch_identity("Wolf", "wolf", "a.host", now=10)
    again = repo.touch_identity("Wolf", "wolf", "a.host", now=20)
    other = repo.touch_identity("Wolf", "evil", "b.host", now=30)

    assert first == again != other
    rows = repo.identities("Wolf")
    assert [(r["host"], r["hits"]) for r in rows] == [
        ("a.host", 2),
        ("b.host", 1),
    ]
    assert rows[0]["first_seen"] == 10
    assert rows[0]["last_seen"] == 20


def test_known_identities_newest_first_with_address_only(repo):
    repo.touch_identity("Wolf", "wolf", "a.host", now=10)
    repo.touch_identity("Wolf_", "wolf", "a.host", now=30)
    repo.touch_identity("Wolf", "wolf", "a.host", now=20)
    repo.identity_for_message("Ghost", None, None)
    HistoryRepository(repo.connection, "irc.other.net").touch_identity(
        "Fox", "fox", "b.host"
    )

    assert repo.known_identities(10) == [
        ("Wolf_", "wolf", "a.host", 1),
        ("Wolf", "wolf", "a.host", 2),
    ]
    assert repo.known_identities(1) == [("Wolf_", "wolf", "a.host", 1)]


def test_identities_are_per_server(repo):
    repo.touch_identity("Wolf", "wolf", "a.host")
    other_server = HistoryRepository(repo.connection, "irc.other.net")
    other_server.touch_identity("Wolf", "wolf", "a.host")

    assert len(repo.identities("Wolf")) == 1
    assert len(other_server.identities("Wolf")) == 1


def test_message_without_address_uses_most_used_identity(repo):
    repo.touch_identity("Wolf", "evil", "b.host")
    main = repo.touch_identity("Wolf", "wolf", "a.host")
    repo.touch_identity("Wolf", "wolf", "a.host")

    assert repo.identity_for_message("Wolf", None, None) == main
    assert repo.identity_for_message("Wolf", "wolf", "a.host") == main


def test_unknown_nick_gets_an_identity_without_hits(repo):
    user_id = repo.identity_for_message("Newbie", None, None)
    row = repo.identities("Newbie")[0]

    assert row["id"] == user_id
    assert row["hits"] == 0
    assert (row["username"], row["host"]) == ("", "")
    # a second message reuses it
    assert repo.identity_for_message("Newbie", None, None) == user_id


def test_recent_returns_newest_visible_messages_oldest_first(repo):
    user_id = repo.touch_identity("Wolf", "wolf", "a.host")
    for second in range(1, 6):
        repo.insert_message(
            "#Chan", "chat", f"m{second}", timestamp=second, user_id=user_id
        )
    repo.insert_message("#chan", "chat", "blocked", timestamp=7, hidden=True)
    repo.insert_message("#other", "chat", "elsewhere", timestamp=8)

    rows = repo.recent("#CHAN", 3)

    assert [row.content for row in rows] == ["m3", "m4", "m5"]
    assert rows[-1].nick == "Wolf"
    assert rows[-1].host == "a.host"
    assert rows[-1].hits == 1
    assert rows[-1].channel == "#chan"


def test_older_than_pages_backwards(repo):
    ids = [
        repo.insert_message("#c", "chat", f"m{n}", timestamp=n)
        for n in range(1, 8)
    ]
    rows = repo.older_than("#c", ids[4], 3)
    assert [row.content for row in rows] == ["m2", "m3", "m4"]


def test_system_message_has_no_user(repo):
    repo.insert_message("#c", "system", "Server says hi", timestamp=1)
    row = repo.recent("#c", 1)[0]
    assert row.user_id is None
    assert row.author is None


def test_display_name_wins_for_author(repo):
    user_id = repo.touch_identity("Dead", "d", "h")
    repo.insert_message(
        "#c",
        "death",
        "Dead died",
        timestamp=1,
        user_id=user_id,
        display_name="Reporter",
        faction="Duty",
    )
    row = repo.recent("#c", 1)[0]
    assert row.author == "Reporter"
    assert row.nick == "Dead"
    assert row.faction == "Duty"


def test_prune_removes_old_messages_and_stale_orphans(repo):
    now = 1000 * SECONDS_PER_DAY
    old = now - 40 * SECONDS_PER_DAY
    stale = repo.touch_identity("Gone", "g", "h", now=old)
    seen_lately = repo.touch_identity("Lurker", "l", "h", now=now)
    active = repo.touch_identity("Active", "a", "h", now=old)
    repo.insert_message("#c", "chat", "ancient", timestamp=old, user_id=stale)
    repo.insert_message("#c", "chat", "new", timestamp=now, user_id=active)

    deleted = repo.prune(30, now=now)

    assert deleted == 1
    assert [row.content for row in repo.recent("#c", 10)] == ["new"]
    assert repo.identities("Gone") == []
    assert repo.identities("Lurker")[0]["id"] == seen_lately
    assert repo.identities("Active")[0]["id"] == active


def test_prune_forever_keeps_everything(repo):
    repo.insert_message("#c", "chat", "ancient", timestamp=1)
    assert repo.prune(0) == 0
    assert repo.count_messages() == 1


def test_clear_forgets_everything(repo):
    user_id = repo.touch_identity("Wolf", "wolf", "a.host")
    repo.insert_message("#c", "chat", "hi", user_id=user_id)

    repo.clear()

    assert repo.count_messages() == 0
    assert repo.identities("Wolf") == []


def test_casefold_function_handles_cyrillic(repo):
    repo.insert_message("#c", "chat", "Привет СТАЛКЕР", timestamp=1)
    found = repo.connection.execute(
        "SELECT content FROM messages WHERE casefold(content) LIKE ?",
        ("%сталкер%",),
    ).fetchall()
    assert len(found) == 1


def test_older_than_skips_hidden_and_other_channels(repo):
    ids = [
        repo.insert_message("#c", "chat", f"m{n}", timestamp=n)
        for n in range(3)
    ]
    repo.insert_message("#c", "chat", "secret", timestamp=1, hidden=True)
    repo.insert_message("#d", "chat", "elsewhere", timestamp=1)
    rows = repo.older_than("#c", ids[-1] + 10, 10)
    assert [row.content for row in rows] == ["m0", "m1", "m2"]


def test_private_message_keeps_the_partners_faction_of_then(repo):
    wolf = repo.touch_identity("Wolf", "wolf", "a.host")
    me = repo.touch_identity("Me", "me", "b.host")
    repo.insert_message(
        "wolf", "pm", "hi", timestamp=1, user_id=me, faction="Freedom"
    )
    repo.insert_message(
        "wolf", "pm", "yo", timestamp=2, user_id=wolf, faction="Duty"
    )
    repo.insert_message(
        "wolf", "pm", "new suit", timestamp=3, user_id=me, faction="Loner"
    )
    repo.insert_message(
        "wolf", "pm", "nice", timestamp=4, user_id=wolf, faction="Bandit"
    )
    repo.insert_message("#c", "chat", "hello", timestamp=5, user_id=wolf)

    rows = repo.recent("wolf", 10)
    channel_row = repo.recent("#c", 1)[0]

    # nothing earlier from Wolf: their next message tells their faction
    assert [row.target_faction for row in rows] == [
        "Duty",
        "Freedom",
        "Duty",
        "Loner",
    ]
    assert channel_row.target_faction is None
