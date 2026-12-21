"""The block list window: lists, the nick tester and the word tester."""

from types import SimpleNamespace

import pytest

from pysaic.history.types import AuthorSuggestion
from pysaic.ui.block_list_window import (
    MATCH_TAG,
    NOTHING_BLOCKED,
    PATTERN_TAG,
    BlockListWindow,
)
from pysaic.ui.history.tests.conftest import start_tk

IDENTITIES = [
    ("Wolf_", "wolf", "den.host", 3),
    ("Wolf", "wolf", "den.host", 9),
    ("BigWolf", "big", "big.host", 1),
    ("Sheep", "sheep", "den.host", 2),
    ("Fox", "fox", "fox.host", 5),
]


class _Color(str):
    def __getattr__(self, _name):
        return self


def _config(users=None, words=None):
    return SimpleNamespace(
        colors=_Color("#cccccc"),
        font=SimpleNamespace(name="TkFixedFont", size=10),
        blocked_users=users or {},
        blocked_words=words or [],
    )


@pytest.fixture()
def root():
    window = start_tk()
    yield window
    window.destroy()


def _window(root, config, identities=IDENTITIES):
    return BlockListWindow(root, config, known_identities=lambda: identities)


def _type_sample(window: BlockListWindow, text: str):
    window.sample_text.delete("1.0", "end")
    window.sample_text.insert("1.0", text)
    window.check_word_pattern()


def _marked(window: BlockListWindow, tag=PATTERN_TAG) -> list[str]:
    ranges = window.sample_text.tag_ranges(tag)
    return [
        window.sample_text.get(start, end)
        for start, end in zip(ranges[::2], ranges[1::2], strict=True)
    ]


def test_shows_both_lists(root):
    window = _window(
        root, _config({"Wolf": set(), "Bandit": {"x.y"}}, ["spam", "b*y"])
    )

    assert window.users_list.get(0, "end") == ("Bandit", "Wolf")
    assert window.words_list.get(0, "end") == ("spam", "b*y")


def test_empty_lists_say_none(root):
    window = _window(root, _config(), identities=[])

    assert window.users_list.get(0, "end") == (NOTHING_BLOCKED,)
    assert window.words_list.get(0, "end") == (NOTHING_BLOCKED,)
    assert window.nicks_list.get(0, "end") == ()
    assert window.nick_status.cget("text") == (
        "Nobody from your history is blocked."
    )


def test_nick_pattern_lists_matching_players_from_history(root):
    window = _window(root, _config())
    window.nick_pattern_var.set("wolf*")

    assert window.nicks_list.get(0, "end") == (
        "Wolf_  wolf@den.host",
        "Wolf  wolf@den.host",
    )
    assert window.nick_status.cget("text") == (
        "2 nick and address pairs, 0 blocked already"
    )


def test_nick_pattern_marks_who_is_blocked_already(root):
    window = _window(root, _config({"Wolf": {"den.host"}}))
    window.nick_pattern_var.set("*o*")

    assert window.nicks_list.get(0, "end") == (
        "Wolf_  wolf@den.host  (blocked by address of Wolf)",
        "Wolf  wolf@den.host  (blocked)",
        "BigWolf  big@big.host",
        "Fox  fox@fox.host",
    )
    assert window.nick_status.cget("text") == (
        "4 nick and address pairs, 2 blocked already"
    )


def test_nick_pattern_without_match(root):
    window = _window(root, _config())
    window.nick_pattern_var.set("Bear?")

    assert window.nicks_list.get(0, "end") == ()
    assert window.nick_status.cget("text") == (
        "No player in your history matches."
    )


def test_empty_nick_pattern_lists_who_is_blocked_now(root):
    window = _window(root, _config({"Wolf*": {"den.host"}}))

    assert window.nicks_list.get(0, "end") == (
        "Wolf_  wolf@den.host  (blocked by Wolf*)",
        "Wolf  wolf@den.host  (blocked by Wolf*)",
        "Sheep  sheep@den.host  (blocked by address of Wolf*)",
    )


def test_picking_a_player_puts_it_in_the_nick_tester(root):
    window = _window(root, _config({"Wolf*": set()}))
    window.users_list.selection_set(0)
    window._user_selected()

    assert window.nick_pattern_var.get() == "Wolf*"


def test_word_pattern_marks_matches(root):
    window = _window(root, _config())
    window.pattern_var.set("sp?m")
    _type_sample(window, "SPAM and spum, not spm")

    assert _marked(window) == ["SPAM", "spum"]
    assert window.word_status.cget("text") == (
        "sp?m matches: this message would be blocked.\n"
        "Not blocked by current patterns."
    )


def test_word_pattern_without_match(root):
    window = _window(root, _config())
    window.pattern_var.set("[!s]pam")
    _type_sample(window, "spam")

    assert _marked(window) == []
    assert window.word_status.cget("text") == (
        "[!s]pam doesn't match.\nNot blocked by current patterns."
    )


def test_pattern_and_blocked_words_both_shown(root):
    window = _window(root, _config(words=["k*pka"]))
    window.pattern_var.set("auto 12")
    _type_sample(window, "kupka auto 12")

    assert _marked(window) == ["auto 12"]
    assert _marked(window, MATCH_TAG) == ["kupka"]
    assert window.word_status.cget("text") == (
        "auto 12 matches: this message would be blocked.\n"
        "Blocked now by: k*pka"
    )


def test_empty_word_pattern_tests_all_blocked_words(root):
    window = _window(root, _config(words=["spam", "b*y", "ham"]))
    _type_sample(window, "buy spam")

    assert _marked(window, MATCH_TAG) == ["buy", "spam"]
    assert _marked(window) == []
    assert window.word_status.cget("text") == "Blocked now by: spam, b*y"


def test_picking_a_word_puts_it_in_the_word_tester(root):
    window = _window(root, _config(words=["spam", "b*y"]))
    window.words_list.selection_set(1)
    window._word_selected()

    assert window.pattern_var.get() == "b*y"


def test_refresh_shows_new_entries_and_history(root):
    config = _config(words=["spam"])
    identities = []
    window = _window(root, config, identities=identities)
    config.blocked_words.append("ham")
    config.blocked_users["Fox"] = set()
    identities.append(("Fox", "fox", "fox.host", 5))
    window.refresh()

    assert window.words_list.get(0, "end") == ("spam", "ham")
    assert window.users_list.get(0, "end") == ("Fox",)
    assert window.nicks_list.get(0, "end") == ("Fox  fox@fox.host  (blocked)",)


def _suggest(prefix, limit):
    return [
        AuthorSuggestion(nick, username, host, hits, 1)
        for nick, username, host, hits in IDENTITIES
        if nick.lower().startswith(prefix.lower())
    ][:limit]


def test_nick_box_suggests_nicks_from_history(root):
    window = BlockListWindow(
        root,
        _config(),
        known_identities=lambda: IDENTITIES,
        suggest_nicks=_suggest,
    )
    window.nick_pattern_var.set("wo")

    assert window.nick_suggestions.get(0, "end") == ("Wolf_", "Wolf")
    window.nick_suggestions.selection_set(1)
    window.nick_autocomplete.pick()

    assert window.nick_pattern_var.get() == "Wolf"
    assert not window.nick_suggestions.winfo_ismapped()
    assert window.nicks_list.get(0, "end") == ("Wolf  wolf@den.host",)


def test_picking_a_blocked_player_does_not_suggest(root):
    window = BlockListWindow(
        root,
        _config({"Wolf": set()}),
        known_identities=lambda: IDENTITIES,
        suggest_nicks=_suggest,
    )
    window.users_list.selection_set(0)
    window._user_selected()

    assert window.nick_suggestions.get(0, "end") == ()


def test_block_buttons_run_block_commands(root):
    commands = []
    window = BlockListWindow(
        root,
        _config({"Wolf*": set()}, ["spam"]),
        known_identities=lambda: IDENTITIES,
        run_command=commands.append,
    )
    window.nick_pattern_var.set(" @Fox? ")
    window.block_nick_pattern()
    window.pattern_var.set("free*money")
    window.block_word_pattern()
    window.users_list.selection_set(0)
    window.remove_user()
    window.words_list.selection_set(0)
    window.remove_word()

    assert commands == [
        "block add Fox?",
        "blockword add free*money",
        "block del Wolf*",
        "blockword del spam",
    ]


def test_block_buttons_do_nothing_without_input(root):
    commands = []
    window = BlockListWindow(
        root,
        _config(),
        known_identities=lambda: [],
        run_command=commands.append,
    )
    window.block_nick_pattern()
    window.block_word_pattern()
    # "(none)" can't be removed
    window.users_list.selection_set(0)
    window.remove_user()
    window.remove_word()

    assert commands == []
