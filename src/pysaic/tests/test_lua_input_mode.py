"""Whisper mode in game (pysaic_input_mode.script), run with lupa."""

from pathlib import Path

import pytest

lupa = pytest.importorskip("lupa")

INPUT_MODE_SCRIPT = (
    Path(__file__).parents[3]
    / "gamedata"
    / "scripts"
    / "pysaic_input_mode.script"
)


@pytest.mark.parametrize(
    "typed_nick, expected",
    (
        ("kovboy", "Kovboy"),
        ("@KOVBOY", "Kovboy"),
        ("Kovboy", "Kovboy"),
        ("nobody", "nobody"),
    ),
)
def test_whisper_takes_nick_from_user_list(typed_nick, expected):
    lua_runtime = lupa.LuaRuntime()
    lua_runtime.execute('pysaic_state = {users = {["Kovboy"] = {}}}')
    lua_runtime.execute(INPUT_MODE_SCRIPT.read_text(encoding="utf-8"))
    script = lua_runtime.globals()

    assert script.process_input(f"/w {typed_nick} hi") == f"/msg {expected} hi"
    assert script.get_whisper_target() == expected
