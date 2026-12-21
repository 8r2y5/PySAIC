"""Blocked word patterns: shell-style (*, ?, [seq], [!seq]), anywhere, any case."""

import time

import pytest

from pysaic.use_cases.block_patterns import (
    find_all_matches,
    find_pattern,
    first_blocking_pattern,
    matches_whole,
)


@pytest.mark.parametrize(
    "pattern, text, expected",
    [
        # plain words work as before: found anywhere in the message
        ("spam", "buy spam now", (4, 8)),
        ("spam", "nothing here", None),
        # letter case is ignored
        ("SPAM", "Spam!", (0, 4)),
        ("*", "anything", (0, 8)),
        ("**", "", (0, 0)),
        ("", "anything", None),
        ("sp?m", "spum", (0, 4)),
        ("sp?m", "spm", None),
        ("b*y", "a buy", (2, 5)),
        ("b*y", "a bu", None),
        ("*free*money*", "get free easy money!", (4, 19)),
        ("[sz]pam", "zpam", (0, 4)),
        ("[!sz]pam", "spam", None),
        ("[!sz]pam", "xpam", (0, 4)),
        ("[a-c]x", "bx", (0, 2)),
        ("[z-a]x", "bx", None),
        # "]" first in a set is a character
        ("[]]x", "]x", (0, 2)),
        ("[!]]x", "ax", (0, 2)),
        # unclosed "[" is a plain character
        ("[abc", "x[abc", (1, 5)),
        # "*" and "?" inside a set are plain characters
        ("[*]", "a*b", (1, 2)),
        ("[?]x", "ax ?x", (3, 5)),
        # regex characters mean nothing special
        ("a.b", "axb", None),
        ("a.b", "a.b", (0, 3)),
        ("(x)+", "(x)+", (0, 4)),
        ("[\\d]", "\\", (0, 1)),
        ("[\\d]", "5", None),
        ("^", "a^b", (1, 2)),
        ("[^a]", "^", (0, 1)),
    ],
)
def test_find_pattern(pattern, text, expected):
    assert find_pattern(pattern, text) == expected


def test_find_all_matches_marks_every_place():
    assert find_all_matches("a?", "abacad") == [(0, 2), (2, 4), (4, 6)]
    assert find_all_matches("x", "abc") == []
    assert find_all_matches("*", "abc") == [(0, 3)]


def test_first_blocking_pattern():
    assert first_blocking_pattern(["ham", "sp*m"], "SPAAM here") == "sp*m"
    assert first_blocking_pattern(["ham"], "spam") is None
    assert first_blocking_pattern([], "spam") is None


def test_many_stars_stay_fast():
    """A hostile-looking pattern must not slow down incoming messages."""
    pattern = "*a" * 40 + "*b"
    message = "a" * 512
    started = time.perf_counter()
    for _ in range(50):
        assert find_pattern(pattern, message) is None
    assert time.perf_counter() - started < 1


@pytest.mark.parametrize(
    "pattern, nick, expected",
    [
        ("Wolf", "Wolf", True),
        ("Wolf", "wolf", True),
        ("Wolf", "Wolf_", False),
        ("Wolf", "BigWolf", False),
        ("Wolf*", "Wolf", True),
        ("Wolf*", "Wolf_", True),
        ("Wolf*", "BigWolf", False),
        ("*Wolf", "BigWolf", True),
        ("*Wolf", "Wolf_", False),
        ("*wolf*", "BigWolf_", True),
        ("Wolf?", "Wolf_", True),
        ("Wolf?", "Wolf", False),
        ("W*f", "Wolf", True),
        ("W*f", "Wolfy", False),
        ("W*f*f", "Wolff", True),
        ("[WB]olf", "Bolf", True),
        ("[!W]olf", "Wolf", False),
        ("*", "Anyone", True),
        ("", "Wolf", False),
        ("[a]x[b]", "axb", True),
        ("[a]x[b]", "axbb", False),
    ],
)
def test_matches_whole(pattern, nick, expected):
    assert matches_whole(pattern, nick) is expected
