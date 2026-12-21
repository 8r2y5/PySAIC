"""
Blocked words and blocked nicks are light, shell-style patterns (like
fnmatch) that ignore letter case:

    *       matches everything
    ?       matches any single character
    [seq]   matches any character in seq
    [!seq]  matches any char not in seq

A word is found anywhere in a message, so a plain word works as before.
A nick pattern has to match the whole nick: "Wolf*" blocks "Wolf_" but not
"BigWolf".

The pattern is split on "*" into parts that each match a fixed number of
characters. Each part is looked up after the end of the previous one, so a
pattern can never make matching slow, however many "*" it has.
"""

import re
from functools import lru_cache

STAR = "*"
PATTERN_FLAGS = re.IGNORECASE | re.DOTALL
NEVER_MATCHES = "(?!)"


def _character_class(content: str) -> str:
    """Regex for the inside of [...] (content without the brackets)."""
    negate = content.startswith("!")
    if negate:
        content = content[1:]
    items = []
    position = 0
    while position < len(content):
        first = content[position]
        is_range = position + 2 < len(content) and content[position + 1] == "-"
        if is_range:
            last = content[position + 2]
            # a backwards range like [z-a] matches nothing, as in fnmatch
            if first <= last:
                items.append(f"{re.escape(first)}-{re.escape(last)}")
            position += 3
        else:
            items.append(re.escape(first))
            position += 1
    if not items:
        return "." if negate else NEVER_MATCHES
    return f"[{'^' if negate else ''}{''.join(items)}]"


def _bracket_end(pattern: str, start: int) -> int:
    """Index of the "]" closing the "[" at start, or -1 if there is none."""
    position = start + 1
    if position < len(pattern) and pattern[position] == "!":
        position += 1
    # "]" right after "[" or "[!" is a character, not the end
    if position < len(pattern) and pattern[position] == "]":
        position += 1
    return pattern.find("]", position)


def pattern_parts(pattern: str) -> list[str]:
    """
    The pattern as regexes between its "*"s. Each one matches a fixed
    number of characters; empty ones (from "**" or a "*" at either end)
    are left out.
    """
    parts = []
    current = []
    position = 0
    while position < len(pattern):
        character = pattern[position]
        if character == STAR:
            if current:
                parts.append("".join(current))
                current = []
            position += 1
        elif character == "?":
            current.append(".")
            position += 1
        elif character == "[":
            end = _bracket_end(pattern, position)
            if end == -1:
                current.append(re.escape(character))
                position += 1
            else:
                current.append(_character_class(pattern[position + 1 : end]))
                position = end + 1
        else:
            current.append(re.escape(character))
            position += 1
    if current:
        parts.append("".join(current))
    return parts


@lru_cache(maxsize=256)
def _compiled_parts(pattern: str) -> tuple[re.Pattern, ...]:
    return tuple(
        re.compile(part, PATTERN_FLAGS) for part in pattern_parts(pattern)
    )


def find_pattern(
    pattern: str, text: str, start: int = 0
) -> tuple[int, int] | None:
    """
    (start, end) of the first place in text, from start on, that the
    pattern matches, or None. An empty pattern matches nothing; a pattern
    made only of "*" matches the whole text.
    """
    if not pattern or not isinstance(text, str):
        return None
    parts = _compiled_parts(pattern)
    if not parts:
        return (start, len(text))
    position = start
    match_start = None
    for part in parts:
        found = part.search(text, position)
        if found is None:
            return None
        if match_start is None:
            match_start = found.start()
        position = found.end()
    return (match_start, position)


def find_all_matches(pattern: str, text: str) -> list[tuple[int, int]]:
    """Every place the pattern matches in text, without overlaps."""
    matches = []
    position = 0
    while position <= len(text):
        found = find_pattern(pattern, text, position)
        if found is None:
            break
        matches.append(found)
        # only a pattern made of "*" can match nothing, or up to the end
        if found[1] == found[0] or found[1] >= len(text):
            break
        position = found[1]
    return matches


def matches_whole(pattern: str, text: str) -> bool:
    """
    True when the pattern matches all of text (any case), like fnmatch:
    "Wolf*" matches "Wolf" and "wolf_" but not "BigWolf".
    """
    if not pattern or not isinstance(text, str):
        return False
    parts = _compiled_parts(pattern)
    if not parts:
        return True  # only "*"
    starts_free = pattern.startswith(STAR)
    ends_free = pattern.endswith(STAR)
    if len(parts) == 1 and not (starts_free or ends_free):
        return parts[0].fullmatch(text) is not None
    position = 0
    for index, part in enumerate(parts):
        if index == len(parts) - 1 and not ends_free:
            return _ends_with(part, text, position)
        if index == 0 and not starts_free:
            found = part.match(text)
        else:
            found = part.search(text, position)
        if found is None:
            return False
        position = found.end()
    return True


def _ends_with(part: re.Pattern, text: str, position: int) -> bool:
    """
    True when part matches the very end of text without starting before
    position. Parts match a fixed number of characters, so only one start
    can work, but its length isn't known here: try them from the end.
    """
    return any(
        part.fullmatch(text, start) is not None
        for start in range(len(text), position - 1, -1)
    )


def blocked_nick_entry(blocked_nicks, nick: str) -> str | None:
    """
    The /block entry (a nick or a nick pattern like "Wolf*") that covers
    nick, or None. An exact entry wins over a pattern.
    """
    if not nick:
        return None
    if nick in blocked_nicks:
        return nick
    for entry in blocked_nicks:
        if matches_whole(entry, nick):
            return entry
    return None


def first_blocking_pattern(patterns, text: str) -> str | None:
    """The first of patterns found in text, or None."""
    for pattern in patterns:
        if find_pattern(pattern, text) is not None:
            return pattern
    return None
