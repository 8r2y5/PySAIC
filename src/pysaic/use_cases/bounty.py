"""
Bounty squads: dev-only test commands and status lines from the game.

/bountytest <faction> <tier> [size] sends a squad after yourself (PYSAIC_DEBUG=1).
The game answers with Bounty/... status lines, shown here as notices.
/bountyprice <faction> <tier> [size] [follow] shows what a contract on you
would cost (PYSAIC_DEBUG=1).
"""

import logging
import uuid
from typing import NamedTuple, Optional

from pysaic.use_cases.bounty_pricing import (
    BASE_PRICE,
    BountyPrice,
    LocationMode,
)

logger = logging.getLogger(__name__)

MAX_SIZE = 20
DEFAULT_SIZE = 4

# what a player may type -> faction id the game knows
FACTION_ALIASES = {
    "stalker": "stalker",
    "loner": "stalker",
    "loners": "stalker",
    "bandit": "bandit",
    "bandits": "bandit",
    "csky": "csky",
    "clearsky": "csky",
    "dolg": "dolg",
    "duty": "dolg",
    "freedom": "freedom",
    "killer": "killer",
    "merc": "killer",
    "mercs": "killer",
    "mercenaries": "killer",
    "army": "army",
    "military": "army",
    "ecolog": "ecolog",
    "ecologist": "ecolog",
    "ecologists": "ecolog",
    "monolith": "monolith",
    "renegade": "renegade",
    "renegades": "renegade",
    "greh": "greh",
    "sin": "greh",
    "isg": "isg",
    "unknown": "isg",
}
TIERS = ("novice", "advanced", "veteran", "alpha")

FACTION_NAMES = {
    "stalker": "Loners",
    "bandit": "Bandits",
    "csky": "Clear Sky",
    "dolg": "Duty",
    "freedom": "Freedom",
    "killer": "Mercenaries",
    "army": "Military",
    "ecolog": "Ecologists",
    "monolith": "Monolith",
    "renegade": "Renegades",
    "greh": "Sin",
    "isg": "Unknown Faction",
}

# contract id -> faction id, for naming squads in notices
sent_contracts: dict[str, str] = {}


class BountyTestRequest(NamedTuple):
    contract_id: str
    faction: str
    tier: str
    size: int

    def to_game_line(self) -> str:
        return (
            f"Bounty/Spawn/{self.contract_id}/{self.faction}/"
            f"{self.tier}/{self.size}"
        )


def remember_contract(request: "BountyTestRequest") -> None:
    sent_contracts[request.contract_id] = request.faction


def squad_label(contract_id: str) -> str:
    faction = sent_contracts.get(contract_id)
    name = FACTION_NAMES.get(faction, "Bounty") if faction else "Bounty"
    return f"{name} squad #{contract_id[:4]}"


def describe_killer(killer: str) -> str:
    match killer:
        case "actor":
            return "you"
        case "self" | "none":
            return "nobody (the Zone)"
    community, _, section = killer.partition(":")
    if section:
        return f"{FACTION_NAMES.get(community, community)} ({section})"
    return killer


def new_contract_id() -> str:
    return uuid.uuid4().hex[:12]


TEST_USAGE = (
    "Usage: /bountytest <faction> <novice|advanced|veteran|alpha> [size 1-20]"
)
PRICE_USAGE = (
    "Usage: /bountyprice <faction> <novice|advanced|veteran|alpha> "
    "[size 1-20] [follow]"
)


def _parse_squad(words: list[str], usage: str) -> tuple[str, str, int] | str:
    """<faction> <tier> [size] -> (faction, tier, size), or an error text."""
    if len(words) not in (2, 3):
        return usage
    faction = FACTION_ALIASES.get(words[0].lower())
    if faction is None:
        return f"Unknown faction: {words[0]}"
    tier = words[1].lower()
    if tier not in TIERS:
        return f"Unknown squad tier: {words[1]}"
    size = DEFAULT_SIZE
    if len(words) == 3:
        if not words[2].isdigit() or not 1 <= int(words[2]) <= MAX_SIZE:
            return f"Squad size must be 1-{MAX_SIZE}"
        size = int(words[2])
    return faction, tier, size


def parse_bounty_test(params: Optional[str]) -> BountyTestRequest | str:
    """Returns the request, or an error text for the player."""
    squad = _parse_squad((params or "").split(), TEST_USAGE)
    if isinstance(squad, str):
        return squad
    return BountyTestRequest(new_contract_id(), *squad)


class BountyPriceRequest(NamedTuple):
    faction: str
    tier: str
    size: int
    mode: LocationMode
    follow: bool


def parse_bounty_price(params: Optional[str]) -> BountyPriceRequest | str:
    """Returns the request, or an error text for the player."""
    words = (params or "").split()
    follow = bool(words) and words[-1].lower() == "follow"
    if follow:
        words = words[:-1]
    squad = _parse_squad(words, PRICE_USAGE)
    if isinstance(squad, str):
        return squad
    return BountyPriceRequest(*squad, LocationMode.current_map, follow)


def describe_price(price: Optional[BountyPrice]) -> str:
    if price is None:
        return (
            "No price: the game hasn't sent its bounty info yet "
            "(loading, away or old script), or squads can't come here."
        )
    steps = ", ".join(f"{what} x{value:g}" for what, value in price.breakdown)
    capped = " (capped)" if price.capped else ""
    return (
        f"Bounty price: {price.total:,} RU{capped}. "
        f"{BASE_PRICE:,} x {steps}."
    )


FAILURE_TEXT = {
    "bad_request": "the game refused the request",
    "too_many": "too many bounty contracts at once",
    "no_squad_section": "no squad of that faction exists in your game",
    "create_failed": "the game could not create the squad",
}


def describe_status(rest: str) -> Optional[str]:
    """Bounty/<rest> line from the game -> notice text, or None to stay quiet."""
    parts = rest.split("/")
    action, args = parts[0], parts[1:]
    label = squad_label(args[0]) if args else "Bounty squad"
    match action:
        case "Spawned" if len(args) == 3:
            return f"{label}: wave {args[1]} arrived ({args[2]} members)."
        case "Near" if len(args) == 1:
            return f"{label} is close to you."
        case "PdaOpened" if len(args) == 2:
            return f"{label}: you opened its leader's PDA."
        case "Alive" if len(args) == 3:
            return f"{label}: {args[1]} of {args[2]} left."
        case "Died" if len(args) == 5:
            _, npc_id, section, killer, cause = args
            return (
                f"{label}: {section} (id {npc_id}) killed by "
                f"{describe_killer(killer)}, {cause}."
            )
        case "StormLoss" if len(args) == 2:
            return (
                f"{label} lost members to the storm, "
                "they will come back after it."
            )
        case "Wiped" if len(args) == 1:
            return f"{label} wiped out."
        case "DiedOnTheWay" if len(args) == 1:
            return f"{label} died on the way."
        case "Despawned" if len(args) == 1:
            return f"{label} gave up and left."
        case "Killed" if len(args) == 1:
            return f"{label} killed you."
        case "KilledByOther" if len(args) == 1:
            return f"{label} is over, something else killed you."
        case "Failed" if len(args) == 2:
            reason = FAILURE_TEXT.get(args[1], "unknown reason")
            return f"{label} failed: {reason}."
    logger.warning("Unknown bounty line: %r", rest)
    return None
