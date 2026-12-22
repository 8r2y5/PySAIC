"""
Contract notes on the PDAs of bounty hunters (res/bounty_notes.xml).

The app writes them when the squad arrives and sends them to the game,
which only puts them on the PDA of a hunter who dies. A note can be
limited to a hired faction, its relation to the target, the squad tier
and the order (where it waits, follows or not). Notes naming who paid
($attacker) go only on the last hunter alive, the others never name them.
"""

import logging
import random
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Optional

from pysaic.crc_strings.use_case import XMLFileController

logger = logging.getLogger(__name__)

NOTES_FILE = "bounty_notes.xml"
# the player's own notes, added to the bundled ones
CUSTOM_NOTES_FILE = "bounty_notes_custom.xml"
MAX_NOTE_LENGTH = 400
HUNTER_NOTES = 3  # different notes for the hunters, the game picks one
FILTERS = ("faction", "relation", "tier", "mode", "follow")
TAG_PATTERN = re.compile(r"\$\w+")


@dataclass(frozen=True)
class Note:
    text: str
    # attribute -> the values it allows; missing = any
    filters: dict


@dataclass(frozen=True)
class Order:
    """What the notes may mention; filters are matched on these."""

    faction: str
    relation: str  # own / friendly / neutral / hostile
    tier: str
    mode: str  # current / next / map
    follow: bool
    tags: dict  # "$target" -> "Fox", ...


def _load_file(filename: str) -> tuple[list[Note], list[str]]:
    file_path = XMLFileController(filename).file_path
    if not file_path.exists():
        return [], []
    try:
        eng_node = ET.parse(file_path).getroot().find("eng")
    except (OSError, ET.ParseError):
        logger.exception("Could not read %s", file_path)
        return [], []
    if eng_node is None:
        return [], []
    notes, crimes = [], []
    for node in eng_node:
        text = " ".join((node.text or "").split())
        if not text or len(text) > MAX_NOTE_LENGTH:
            continue
        if node.tag == "crime":
            crimes.append(text)
        elif node.tag == "note":
            filters = {
                name: {
                    value.strip().lower()
                    for value in node.get(name, "").split(",")
                    if value.strip()
                }
                for name in FILTERS
                if node.get(name)
            }
            notes.append(Note(text, filters))
    return notes, crimes


def load_notes() -> tuple[list[Note], list[str]]:
    notes, crimes = [], []
    for filename in (NOTES_FILE, CUSTOM_NOTES_FILE):
        file_notes, file_crimes = _load_file(filename)
        notes += file_notes
        crimes += file_crimes
    return notes, crimes


def _fits(note: Note, order: Order) -> bool:
    values = {
        "faction": order.faction,
        "relation": order.relation,
        "tier": order.tier,
        "mode": order.mode,
        "follow": "yes" if order.follow else "no",
    }
    return all(
        values[name] in allowed for name, allowed in note.filters.items()
    )


def _fill(text: str, tags: dict) -> str:
    # unknown tags stay as they are, so a typo shows up in the game
    return TAG_PATTERN.sub(
        lambda tag: tags.get(tag.group(), tag.group()), text
    )


def _pick(notes: list[Note], count: int) -> list[Note]:
    """Random notes, each once; ones made for this order come up more."""
    picked: list[Note] = []
    left = list(notes)
    while left and len(picked) < count:
        note = random.choices(
            left, weights=[1 + len(note.filters) for note in left]
        )[0]
        left.remove(note)
        picked.append(note)
    return picked


def write_notes(order: Order) -> tuple[list[str], Optional[str]]:
    """Notes for the hunters and the one for the last hunter (may be
    None: the game falls back to its own text)."""
    notes, crimes = load_notes()
    fitting = [note for note in notes if _fits(note, order)]
    tags = dict(order.tags)
    tags["$crime"] = (
        random.choice(crimes) if crimes else "crossed the wrong man"
    )
    hunter = [note for note in fitting if "$attacker" not in note.text]
    last = [note for note in fitting if "$attacker" in note.text]
    hunter_notes = [
        _fill(note.text, tags) for note in _pick(hunter, HUNTER_NOTES)
    ]
    last_note = next((_fill(note.text, tags) for note in _pick(last, 1)), None)
    return hunter_notes, last_note
