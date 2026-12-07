import re

from pysaic.settings import END_OF_ACTOR_CHARACTER, START_OF_ACTOR_CHARACTER

# NickServ commands whose arguments contain the account password, plus the
# raw IRC PASS command. Matches both raw lines ("PRIVMSG NickServ :IDENTIFY x")
# and dataclass reprs ("content='IDENTIFY x'").
_SECRET_PATTERNS = (
    re.compile(
        r"\b(IDENTIFY|RECOVER|RELEASE|GHOST|REGAIN|REGISTER)\b[^\r\n'\"]*",
        re.IGNORECASE,
    ),
    re.compile(r"(?<![\w-])(PASS)\s+[^\s'\"]+"),
)


def escape_stand_and_end(string: str) -> str:
    return string.replace(START_OF_ACTOR_CHARACTER, "|(:").replace(
        END_OF_ACTOR_CHARACTER, ":)|"
    )


def mask_secrets(string: str) -> str:
    """Hide NickServ/server passwords before a line reaches any log."""
    for pattern in _SECRET_PATTERNS:
        string = pattern.sub(lambda match: f"{match.group(1)} ****", string)
    return string
