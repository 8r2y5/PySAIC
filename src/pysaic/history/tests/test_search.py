from datetime import date, datetime

import pytest

from pysaic.history.migrations import open_and_migrate
from pysaic.history.repository import HistoryRepository
from pysaic.history.service import ChatHistory
from pysaic.history.types import (
    SearchFilter,
    compact_hits,
    is_unrecognised_host,
)


@pytest.fixture()
def repo(tmp_path):
    connection, _ = open_and_migrate(tmp_path / "history.db")
    yield HistoryRepository(connection, "irc.example.org")
    connection.close()


def _at(day, hour=12):
    return int(datetime(2026, 12, day, hour).timestamp())


def _touch(repo, nick, username, host, times):
    user_id = None
    for _ in range(times):
        user_id = repo.touch_identity(nick, username, host)
    return user_id


@pytest.fixture()
def filled(repo):
    wolf = _touch(repo, "Wolf", "wolf", "a.host", 3)
    fox = _touch(repo, "Фокс", "fox", "f.host", 1)
    add = repo.insert_message
    add("#main", "chat", "Going to Rostok", _at(1), wolf, "Duty")
    add("#main", "chat", "РОСТОК is safe", _at(2), fox, "Freedom")
    add("#main", "death", "died near rostok", _at(3), wolf, "Duty", "Ivan")
    add("#main", "chat", "rostok hidden", _at(3), fox, "Freedom", hidden=True)
    add("#trade", "chat", "selling rostok map", _at(4), wolf, "Duty")
    add("wolf", "pm", "100% sure_thing", _at(5), wolf, "Duty")
    return repo


def _contents(rows):
    return [row.content for row in rows]


def test_search_text_is_case_insensitive_for_cyrillic_too(filled):
    rows = filled.search(SearchFilter(text="рОсТоК"), 50)
    assert _contents(rows) == ["РОСТОК is safe"]

    rows = filled.search(SearchFilter(text="ROSTOK"), 50)
    # newest first; hidden left out
    assert _contents(rows) == [
        "selling rostok map",
        "died near rostok",
        "Going to Rostok",
    ]


def test_search_text_treats_like_wildcards_literally(filled):
    assert _contents(filled.search(SearchFilter(text="100%"), 50)) == [
        "100% sure_thing"
    ]
    assert filled.search(SearchFilter(text="e_t"), 50)[0].content == (
        "100% sure_thing"
    )
    assert filled.search(SearchFilter(text="%%"), 50) == []
    assert filled.search(SearchFilter(text="g_i"), 50) == []


def test_search_by_author_matches_nick_or_shown_name(filled):
    rows = filled.search(SearchFilter(author="wolf"), 50)
    assert len(rows) == 4
    rows = filled.search(SearchFilter(author="ivan"), 50)
    assert _contents(rows) == ["died near rostok"]
    rows = filled.search(SearchFilter(author="фокс"), 50)
    assert _contents(rows) == ["РОСТОК is safe"]


def test_search_filters_and_toggles(filled):
    search = SearchFilter(text="rostok", channel="#MAIN")
    assert len(filled.search(search, 50)) == 2

    search.include_events = False
    assert _contents(filled.search(search, 50)) == ["Going to Rostok"]

    search.include_hidden = True
    assert "rostok hidden" in _contents(filled.search(search, 50))

    faction = SearchFilter(faction="Freedom")
    assert _contents(filled.search(faction, 50)) == ["РОСТОК is safe"]


def test_search_date_range_is_inclusive_local_days(filled):
    search = SearchFilter(
        date_from=date(2026, 12, 2), date_to=date(2026, 12, 3)
    )
    assert _contents(filled.search(search, 50)) == [
        "died near rostok",
        "РОСТОК is safe",
    ]
    only_from = SearchFilter(date_from=date(2026, 12, 4))
    assert len(filled.search(only_from, 50)) == 2


def test_search_limit(filled):
    assert len(filled.search(SearchFilter(text="o"), 2)) == 2


def test_empty_filter():
    assert SearchFilter().is_empty
    assert SearchFilter(include_events=False, channel="#a").is_empty
    assert not SearchFilter(text=" x ").is_empty
    assert not SearchFilter(date_to=date(2026, 1, 1)).is_empty


def test_context_returns_messages_around_in_same_channel(repo):
    user = _touch(repo, "Wolf", "wolf", "a.host", 1)
    ids = [
        repo.insert_message("#main", "chat", f"m{i}", 100 + i, user)
        for i in range(10)
    ]
    repo.insert_message("#other", "chat", "elsewhere", 105, user)
    repo.insert_message("#main", "chat", "secret", 106, user, hidden=True)

    rows = repo.context(ids[5], 2)

    assert _contents(rows) == ["m3", "m4", "m5", "m6", "m7"]
    assert repo.context(999, 2) == []
    assert _contents(repo.newer_than("#main", ids[7], 5)) == ["m8", "m9"]


def test_context_includes_a_hidden_target(repo):
    user = _touch(repo, "Wolf", "wolf", "a.host", 1)
    repo.insert_message("#main", "chat", "before", 1, user)
    hidden = repo.insert_message(
        "#main", "chat", "blocked", 2, user, hidden=True
    )
    rows = repo.context(hidden, 5)
    assert _contents(rows) == ["before", "blocked"]


def test_rows_know_other_hits_of_their_nick(repo):
    real = _touch(repo, "Wolf", "wolf", "a.host", 25)
    fake = _touch(repo, "Wolf", "evil", "b.host", 2)
    repo.insert_message("#main", "chat", "real", 1, real)
    repo.insert_message("#main", "chat", "fake", 2, fake)

    real_row, fake_row = repo.recent("#main", 10)

    assert (real_row.hits, real_row.other_hits) == (25, 2)
    assert (fake_row.hits, fake_row.other_hits) == (2, 25)
    assert not real_row.unrecognised_host
    assert fake_row.unrecognised_host
    assert fake_row.identity == ("Wolf", "evil", "b.host")


def test_unrecognised_host_rule():
    assert is_unrecognised_host(4, 20)
    assert not is_unrecognised_host(5, 20)
    assert not is_unrecognised_host(1, 19)
    assert not is_unrecognised_host(1, None)
    assert not is_unrecognised_host(None, 50)


def test_compact_hits():
    assert compact_hits(1) == "1 hit"
    assert compact_hits(42) == "42 hits"
    assert compact_hits(1400) == "1.4k hits"
    assert compact_hits(1000) == "1k hits"
    assert compact_hits(23_456) == "23k hits"
    assert compact_hits(2_150_000) == "2.1M hits"


def test_identity_info(repo):
    _touch(repo, "Wolf", "wolf", "a.host", 30)
    _touch(repo, "Wolf", "evil", "b.host", 2)

    primary = repo.identity_info("Wolf")
    assert primary.address == "Wolf!wolf@a.host"
    assert primary.is_primary and not primary.unrecognised

    fake = repo.identity_info("Wolf", "evil", "b.host")
    assert (fake.hits, fake.primary_hits) == (2, 30)
    assert fake.unrecognised

    never_seen = repo.identity_info("Wolf", "new", "c.host")
    assert never_seen.hits == 0 and never_seen.unrecognised

    assert repo.identity_info("Nobody") is None
    # a nick only known without address (our own messages) has no info
    repo.identity_for_message("Ghost", None, None)
    assert repo.identity_info("Ghost") is None


def test_author_suggestions(repo):
    _touch(repo, "Wolf", "wolf", "a.host", 30)
    _touch(repo, "Wolf", "evil", "b.host", 2)
    _touch(repo, "Wolfram", "wr", "w.host", 5)
    _touch(repo, "Werewolf", "ww", "x.host", 5)
    _touch(repo, "Фокс", "fox", "f.host", 1)

    suggestions = repo.author_suggestions("WOL", 10)

    assert [(item.nick, item.host) for item in suggestions] == [
        ("Wolf", "a.host"),
        ("Wolf", "b.host"),
        ("Wolfram", "w.host"),
    ]
    assert suggestions[0].label == "Wolf  wolf@a.host · 30 hits"
    assert suggestions[2].label == "Wolfram"
    # exact match first
    assert repo.author_suggestions("wolfram", 10)[0].nick == "Wolfram"
    assert [item.nick for item in repo.author_suggestions("фо", 10)] == [
        "Фокс"
    ]
    assert repo.author_suggestions(" ", 10) == []
    assert repo.author_suggestions("_", 10) == []


def test_service_identity_helpers(tmp_path):
    history = ChatHistory.open(tmp_path / "h.db", "irc.example.org")
    real = type("U", (), {"nick": "Wolf", "user": "wolf", "host": "a.host"})
    fake = type("U", (), {"nick": "Wolf", "user": "evil", "host": "b.host"})
    for _ in range(25):
        history.touch(real)
    history.touch(fake)

    assert history.identity_of(real) == ("Wolf", "wolf", "a.host")
    assert history.identity_of("Wolf") is None
    assert not history.is_unrecognised(real)
    assert history.is_unrecognised(fake)
    assert not history.is_unrecognised("Wolf")
    history.close()


def test_disabled_service_search_returns_nothing():
    history = ChatHistory()
    assert history.search(SearchFilter(text="a"), 10) == []
    assert history.author_suggestions("a") == []
    assert history.context(1, 50) == []
    assert history.identity_info("Wolf") is None
    assert not history.is_unrecognised("Wolf")
