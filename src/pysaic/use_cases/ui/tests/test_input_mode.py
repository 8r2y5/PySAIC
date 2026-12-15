import pytest

from pysaic.use_cases.ui.input_mode import (
    InputModeAction,
    InputModeCommand,
    is_valid_nick,
    mode_command_on_space,
    parse_input_mode_command,
    prefix_text,
)


@pytest.mark.parametrize(
    "content, expected",
    (
        ("/s", InputModeCommand(InputModeAction.SAY)),
        ("/say", InputModeCommand(InputModeAction.SAY)),
        (
            "/S hello all",
            InputModeCommand(InputModeAction.SAY, message="hello all"),
        ),
        ("/w Zib", InputModeCommand(InputModeAction.WHISPER, nick="Zib")),
        ("/W Zib", InputModeCommand(InputModeAction.WHISPER, nick="Zib")),
        (
            "/whisper Zib",
            InputModeCommand(InputModeAction.WHISPER, nick="Zib"),
        ),
        ("/w @Zib", InputModeCommand(InputModeAction.WHISPER, nick="Zib")),
        (
            "/w Zib  hi there ",
            InputModeCommand(
                InputModeAction.WHISPER, nick="Zib", message="hi there"
            ),
        ),
        (
            "/w [Mr]_`^{|}-1",
            InputModeCommand(InputModeAction.WHISPER, nick="[Mr]_`^{|}-1"),
        ),
    ),
)
def test_mode_commands(content, expected):
    assert parse_input_mode_command(content) == expected


@pytest.mark.parametrize(
    "content",
    (
        "hello",
        "/trade Zib",
        "/w",
        "/w   ",
        "/s2",
        "/swap",
        "",
        "s",
    ),
)
def test_not_a_mode_command(content):
    assert parse_input_mode_command(content) is None


@pytest.mark.parametrize(
    "nick",
    ("%c[255,0,0,0]x", "a/b", "x" * 31, "@", "zażółć", "a.b", "<b>"),
)
def test_bad_nick_is_refused(nick):
    command = parse_input_mode_command(f"/w {nick} hi")
    assert command.action is InputModeAction.BAD_NICK
    assert command.message == ""


@pytest.mark.parametrize("alias", ("w", "whisper", "msg", "m", "dm", "priv"))
def test_every_private_message_alias_switches(alias):
    assert parse_input_mode_command(f"/{alias} Zib hi") == InputModeCommand(
        InputModeAction.WHISPER, nick="Zib", message="hi"
    )
    assert mode_command_on_space(f"/{alias} Zib") == InputModeCommand(
        InputModeAction.WHISPER, nick="Zib"
    )


def test_nick_rules():
    assert is_valid_nick("x" * 30)
    assert not is_valid_nick("x" * 31)
    assert not is_valid_nick("")
    assert not is_valid_nick("bad\nnick")


def test_prefix_text():
    assert prefix_text(None) == "[Say]"
    assert prefix_text("Zib") == "[Zib]"
    assert prefix_text("y" * 30) == "[" + "y" * 14 + "..]"


def test_mode_command_on_space():
    assert mode_command_on_space("/w Popov") == InputModeCommand(
        InputModeAction.WHISPER, nick="Popov"
    )
    assert mode_command_on_space("/s") == InputModeCommand(InputModeAction.SAY)
    assert mode_command_on_space("/w Popov hi") is None
    assert mode_command_on_space("/w") is None
    assert mode_command_on_space("/w bad%nick") is None
    assert mode_command_on_space("hello") is None


@pytest.mark.parametrize("alias", ("r", "reply", "R"))
def test_reply_commands(alias):
    assert parse_input_mode_command(f"/{alias}") == InputModeCommand(
        InputModeAction.REPLY
    )
    assert parse_input_mode_command(f"/{alias} hi there") == (
        InputModeCommand(InputModeAction.REPLY, message="hi there")
    )
    assert mode_command_on_space(f"/{alias}") == InputModeCommand(
        InputModeAction.REPLY
    )
    assert mode_command_on_space(f"/{alias} hi") is None
