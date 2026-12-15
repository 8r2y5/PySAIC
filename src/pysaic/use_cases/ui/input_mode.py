"""
Sticky chat input mode, like in Guild Wars.

"/w <nick>" switches the chat input to whisper that player until "/s"
switches back to the channel ("Say"). "/w <nick> <message>" and
"/s <message>" switch and send in one go.
"""

import re
from dataclasses import dataclass
from enum import Enum

# IRC nick characters (RFC 2812: letters, digits and []\`_^{|}-). Anything
# else is refused, so a typed nick can't hold spaces, colour codes or "/".
NICK_PATTERN = re.compile(r"[A-Za-z0-9\[\]\\`_^{|}\-]+")
# IRC servers usually cap nicks at 30
MAX_NICK_LENGTH = 30
# longer nicks are shortened in the prefix so it doesn't eat the input line
MAX_PREFIX_NICK_LENGTH = 16

SAY_COMMANDS = {"s", "say"}
# every private message command of CommandUseCase, plus "whisper"
WHISPER_COMMANDS = {"w", "whisper", "msg", "m", "dm", "priv"}
# whisper whoever last sent you a private message
REPLY_COMMANDS = {"r", "reply"}
SAY_PREFIX = "[Say]"


class InputModeAction(Enum):
    SAY = "say"
    WHISPER = "whisper"
    REPLY = "reply"
    BAD_NICK = "bad_nick"


@dataclass(frozen=True)
class InputModeCommand:
    action: InputModeAction
    nick: str = ""
    message: str = ""


def is_valid_nick(nick: str) -> bool:
    return (
        0 < len(nick) <= MAX_NICK_LENGTH
        and NICK_PATTERN.fullmatch(nick) is not None
    )


def parse_input_mode_command(content: str) -> InputModeCommand | None:
    """
    The mode switch typed in the chat input, or None when the input isn't
    one (plain text, other commands, or a bare "/w" that should show help).
    """
    if not content.startswith("/"):
        return None
    command, _, arguments = content[1:].partition(" ")
    command = command.lower()
    arguments = arguments.strip()

    if command in SAY_COMMANDS:
        return InputModeCommand(InputModeAction.SAY, message=arguments)

    if command in REPLY_COMMANDS:
        return InputModeCommand(InputModeAction.REPLY, message=arguments)

    if command in WHISPER_COMMANDS:
        if not arguments:
            return None
        nick, _, message = arguments.partition(" ")
        nick = nick.removeprefix("@")
        if not is_valid_nick(nick):
            return InputModeCommand(InputModeAction.BAD_NICK, nick=nick)
        return InputModeCommand(
            InputModeAction.WHISPER, nick=nick, message=message.strip()
        )

    return None


def mode_command_on_space(text: str) -> InputModeCommand | None:
    """
    The mode switch to make when space is pressed after text, like typing
    "/w Popov" then space. Only a bare "/s", "/r" or "/w <nick>" switches;
    a bad nick doesn't (Enter still reports it).
    """
    command = parse_input_mode_command(text.strip(" "))
    if command is None or command.message:
        return None
    if command.action is InputModeAction.BAD_NICK:
        return None
    return command


def prefix_text(whisper_target: str | None) -> str:
    """Text shown before the chat input: "[Say]" or "[<nick>]"."""
    if not whisper_target:
        return SAY_PREFIX
    shown_nick = whisper_target
    if len(shown_nick) > MAX_PREFIX_NICK_LENGTH:
        shown_nick = shown_nick[: MAX_PREFIX_NICK_LENGTH - 2] + ".."
    return f"[{shown_nick}]"
