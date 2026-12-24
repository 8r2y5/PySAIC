"""
Contract notes on the PDAs of dead bounty hunters, built like death
messages: a format from bounty_formats.xml with its tags filled from the
other bounty_*.xml files in res (see the comments in each file).

The app writes a few when the squad arrives and sends them to the game,
which puts one on the PDA of each squad leader who dies. Every note names
who paid and who is hunted.

The message that comes after a wiped out squad, with the bounty or without
it when others killed the squad, is built the same way from
bounty_payouts.xml. It names who paid, for players who never found the PDA.
"""

import logging
import re
from dataclasses import dataclass
from random import choice
from typing import Optional

from pysaic.crc_strings.use_case import XMLFileController, load_by_key
from pysaic.enums import LocationEnum

logger = logging.getLogger(__name__)

FORMATS_FILE = "bounty_formats.xml"
CRIMES_FILE = "bounty_crimes.xml"
REMARKS_FILE = "bounty_remarks.xml"
PAYOUTS_FILE = "bounty_payouts.xml"
# tag -> file whose lines are keyed (any / faction id / <faction>_<key>)
KEYED_FILES = {
    "source": "bounty_sources.xml",
    "news": "bounty_news.xml",
    "order": "bounty_orders.xml",
    "relation": "bounty_relations.xml",
    "crew": "bounty_crews.xml",
}
NICK_TAGS = ("attacker", "target")
NOTES_PER_CONTRACT = 4  # the game picks one for each dead leader
MAX_NOTE_LENGTH = 400
TAG_PATTERN = re.compile(r"\$(\w+)")
SENTENCE_START = re.compile(r"(^|[.!?]\s+)([a-z])")


@dataclass(frozen=True)
class Order:
    """The contract the notes are about."""

    attacker: str
    target: str
    faction: str  # hired faction id
    target_faction: str  # faction id
    relation: str  # own / friendly / neutral / hostile
    tier: str  # novice / advanced / veteran / alpha
    mode: str  # current / next / map
    follow: bool
    map_id: str  # where the squad hunts
    size: int
    price: int


def _lines_of(records) -> list[str]:
    return [
        " ".join(record.text.split())
        for record in records
        if record.tag == "string" and record.text and record.text.strip()
    ]


def _lines(node) -> list[str]:
    return _lines_of(node.iter("string"))


def _file_lines(filename: str) -> dict[str, list[str]]:
    """key -> lines; a file without keys has its lines under ""."""
    try:
        keyed = {
            node.tag: _lines(node)
            for node in XMLFileController(filename).load()
            if node.tag != "string"
        }
        if keyed:
            return keyed
        flat = _lines_of(XMLFileController(filename, flat=True).load())
    except (OSError, SyntaxError, AttributeError):
        # missing or broken file (ET.ParseError is a SyntaxError)
        logger.warning("Could not read %s", filename)
        return {}
    return {"": flat} if flat else {}


def _keyed(filename: str, faction: str, key: str) -> list[str]:
    """General lines for the key, plus the hired faction's own."""
    lines = _file_lines(filename)
    general = "any" if key == "" else key
    own = faction if key == "" else f"{faction}_{key}"
    return lines.get(general, []) + lines.get(own, [])


def _in_map(map_id: str, map_name: str) -> str:
    try:
        return choice(load_by_key("death_levels.xml", map_id))
    except (StopIteration, IndexError, OSError, SyntaxError):
        return f"in {map_name}"


def _map_name(map_id: str) -> str:
    location = LocationEnum.__members__.get(map_id)
    if location is None or map_id == "unknown":
        return "the Zone"
    return str(location.value)


class BountyNoteUseCase:
    required_tags: tuple[str, ...] = ("attacker", "target")

    def __init__(self, order: Order, faction_names: dict[str, str]):
        self.order = order
        follow = "follow" if order.follow else "stay"
        map_name = _map_name(order.map_id)
        self.pieces = {
            "source": _keyed(KEYED_FILES["source"], order.faction, ""),
            "news": _keyed(KEYED_FILES["news"], order.faction, order.mode),
            "order": _keyed(
                KEYED_FILES["order"], order.faction, f"{order.mode}_{follow}"
            ),
            "relation": _keyed(
                KEYED_FILES["relation"], order.faction, order.relation
            ),
            "crew": _keyed(KEYED_FILES["crew"], order.faction, order.tier),
            "remark": _file_lines(REMARKS_FILE).get("", []),
        }
        crimes = _file_lines(CRIMES_FILE).get("", [])
        self.values = {
            # picked once, so every note tells the same story
            "crime": choice(crimes) if crimes else "crossed the wrong man",
            "map": map_name,
            "in_map": _in_map(order.map_id, map_name),
            "faction": faction_names.get(order.faction, order.faction),
            "target_faction": faction_names.get(
                order.target_faction, order.target_faction
            ),
            "size": str(order.size),
            "price": f"{order.price:,} RU",
        }
        self.formats = self._usable(_file_lines(FORMATS_FILE).get("", []))

    def _usable(self, formats: list[str]) -> list[str]:
        usable = []
        for text in formats:
            tags = set(TAG_PATTERN.findall(text))
            if not all(tag in tags for tag in self.required_tags):
                logger.warning(
                    "Bounty format without %s: %s",
                    " or ".join(f"${tag}" for tag in self.required_tags),
                    text,
                )
                continue
            if all(
                self.pieces.get(tag) or tag in self.values or tag in NICK_TAGS
                for tag in tags
            ):
                usable.append(text)
        return usable

    def _fill(self, text: str) -> str:
        def piece(match):
            tag = match.group(1)
            if lines := self.pieces.get(tag):
                return choice(lines)
            return match.group()

        def value(match):
            return self.values.get(match.group(1), match.group())

        text = TAG_PATTERN.sub(piece, text)  # pieces may hold $map etc.
        text = TAG_PATTERN.sub(value, text)
        text = text.replace("..", ".")
        # capitals before the nicks go in, so nicks keep their case
        text = SENTENCE_START.sub(
            lambda match: match.group(1) + match.group(2).upper(), text
        )
        return text.replace("$attacker", self.order.attacker).replace(
            "$target", self.order.target
        )

    def execute(self) -> Optional[str]:
        """One note, or None when no format fits."""
        if not self.formats:
            return None
        note = self._fill(choice(self.formats))
        return note if len(note) <= MAX_NOTE_LENGTH else None

    def notes(self, count: int = NOTES_PER_CONTRACT) -> list[str]:
        """Different notes for the squad (fewer if the files are small)."""
        written: list[str] = []
        for _ in range(count * 5):
            note = self.execute()
            if note is None:
                break
            if note not in written:
                written.append(note)
            if len(written) == count:
                break
        return written


class BountyPayoutUseCase(BountyNoteUseCase):
    """The message after the squad is dead, from a stalker who isn't in it:
    with the money, or without it when others killed the squad."""

    required_tags = ("attacker",)

    def __init__(
        self,
        order: Order,
        faction_names: dict[str, str],
        with_money: bool = True,
    ):
        super().__init__(order, faction_names)
        lines = _file_lines(PAYOUTS_FILE)
        formats = lines.get("format" if with_money else "format_no_money", [])
        self.pieces.update(lines)
        self.formats = self._usable(formats)


if __name__ == "__main__":
    import inject

    from pysaic.use_cases.bounty import FACTION_NAMES

    logging.basicConfig(level=logging.DEBUG)
    state = type("State", (), {})()
    state.is_game_running = True

    def setup(binder):
        from pysaic.state import State

        binder.bind_to_provider(State, lambda: state)

    inject.configure(setup)
    for order in (
        Order(
            attacker="Wolf",
            target="Balon",
            faction="dolg",
            target_faction="dolg",
            relation="own",
            tier="veteran",
            mode="current",
            follow=False,
            map_id="l08_yantar",
            size=8,
            price=120000,
        ),
        Order(
            attacker="Wolf",
            target="Balon",
            faction="killer",
            target_faction="stalker",
            relation="neutral",
            tier="alpha",
            mode="map",
            follow=True,
            map_id="l04_darkvalley",
            size=12,
            price=2500000,
        ),
    ):
        print(order)
        for note in BountyNoteUseCase(order, FACTION_NAMES).notes():
            print(" ", note)
        for payout in BountyPayoutUseCase(order, FACTION_NAMES).notes():
            print("  payout:", payout)
        for message in BountyPayoutUseCase(
            order, FACTION_NAMES, with_money=False
        ).notes():
            print("  no money:", message)
