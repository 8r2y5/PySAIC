"""The in-game nick completion (pysaic_utils.complete_nick), run with lupa."""

from pathlib import Path

import pytest

lupa = pytest.importorskip("lupa")

UTILS_SCRIPT = (
    Path(__file__).parents[3] / "gamedata" / "scripts" / "pysaic_utils.script"
)
SPECIAL_NICK = "AnatoliY-[DEADCITYSNIPERFORCE]"


@pytest.fixture
def complete_nick():
    lua_runtime = lupa.LuaRuntime()
    lua_runtime.execute(UTILS_SCRIPT.read_text(encoding="utf-8"))
    lua_complete_nick = lua_runtime.globals().complete_nick

    def call(text, nicks):
        users = lua_runtime.table_from({nick: True for nick in nicks})
        return lua_complete_nick(text, users)

    return call


@pytest.mark.parametrize(
    "text, expected",
    (
        ("hi Anat", f"hi {SPECIAL_NICK}"),
        ("hi @anat", f"hi @{SPECIAL_NICK}"),
        ("hi AnatoliY-[DEAD", f"hi {SPECIAL_NICK}"),
        ("hi @AnatoliY-[", f"hi @{SPECIAL_NICK}"),
        ("hi a", None),
        ("hi zz", None),
        ("", None),
    ),
)
def test_completes_nick_with_special_characters(complete_nick, text, expected):
    assert complete_nick(text, [SPECIAL_NICK, "Boris"]) == expected


def test_cycles_through_nick_with_special_characters(complete_nick):
    nicks = [SPECIAL_NICK, "Boris", "Cat"]
    text = "hi @Anat"
    seen = []
    for _ in range(4):
        text = complete_nick(text, nicks)
        seen.append(text)

    assert seen == [
        f"hi @{SPECIAL_NICK}",
        "hi @Boris",
        "hi @Cat",
        f"hi @{SPECIAL_NICK}",
    ]


@pytest.mark.parametrize("nick", ("[ab]", "a-b", "x^y", "a]b", "-[x]-"))
def test_nick_is_never_used_as_a_pattern(complete_nick, nick):
    assert complete_nick(f"hi {nick[:2]}", [nick, "zz"]) == f"hi {nick}"
    assert complete_nick(f"hi {nick}", [nick, "zz"]) == "hi zz"
