"""
Bounty squads, phase 2: the price of a contract.

Always computed by the TARGET's app from its own game's info (zero trust):
a sender's claimed price is only compared with this one.
"""

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Optional

from pysaic.enums import RankEnum, ReputationEnum

logger = logging.getLogger(__name__)

BASE_PRICE = 30_000
PRICE_CAP = 30_000_000
GROUP_SIZE = 4
MAX_SIZE = 20

RANK_MULTIPLIERS = {
    RankEnum.novice: 1.0,
    RankEnum.trainee: 1.0,
    RankEnum.experienced: 3.0,
    RankEnum.professional: 3.0,
    RankEnum.veteran: 9.0,
    RankEnum.expert: 18.0,
    RankEnum.master: 36.0,
    RankEnum.legend: 74.1,
}


class Attitude(StrEnum):
    """How much the hired faction cares about the target's reputation."""

    lawful = "lawful"
    neutral = "neutral"
    criminal = "criminal"


FACTION_ATTITUDES = {
    "dolg": Attitude.lawful,
    "ecolog": Attitude.neutral,
    "csky": Attitude.lawful,
    "army": Attitude.lawful,
    "stalker": Attitude.neutral,
    "freedom": Attitude.neutral,
    "killer": Attitude.neutral,
    "bandit": Attitude.criminal,
    "renegade": Attitude.criminal,
    "monolith": Attitude.criminal,
    "greh": Attitude.criminal,
    "isg": Attitude.criminal,
}

# reputation -> (lawful, neutral, criminal); every bad reputation is
# cheaper, criminals care least
REPUTATION_MULTIPLIERS = {
    ReputationEnum.st_reputation_terrible: (0.75, 0.80, 0.90),
    ReputationEnum.st_reputation_really_bad: (0.80, 0.85, 0.90),
    ReputationEnum.st_reputation_very_bad: (0.85, 0.90, 0.95),
    ReputationEnum.st_reputation_bad: (0.90, 0.95, 0.95),
    ReputationEnum.st_reputation_neutral: (1.15, 1.15, 1.05),
    ReputationEnum.st_reputation_good: (1.50, 1.35, 1.10),
    ReputationEnum.st_reputation_very_good: (1.80, 1.55, 1.15),
    ReputationEnum.st_reputation_really_good: (2.20, 1.80, 1.20),
    ReputationEnum.st_reputation_excellent: (2.60, 2.00, 1.25),
}
ATTITUDE_COLUMNS = {
    Attitude.lawful: 0,
    Attitude.neutral: 1,
    Attitude.criminal: 2,
}

FACTION_MULTIPLIERS = {
    "bandit": 0.80,
    "stalker": 1.00,
    "csky": 1.00,
    "ecolog": 1.10,
    "renegade": 1.15,
    "freedom": 1.15,
    "killer": 1.35,
    "dolg": 1.55,
    "army": 1.75,
    "monolith": 2.40,
    "greh": 2.50,
    "isg": 3.50,
}

TIER_MULTIPLIERS = {
    "novice": 1.0,
    "advanced": 1.3,
    "veteran": 1.7,
    "alpha": 2.6,
}
TIERS_IN_ORDER = ("novice", "advanced", "veteran", "alpha")
# the squad tier that matches a target's rank
MATCHING_TIER = {
    RankEnum.novice: "novice",
    RankEnum.trainee: "novice",
    RankEnum.experienced: "advanced",
    RankEnum.professional: "advanced",
    RankEnum.veteran: "veteran",
    RankEnum.expert: "veteran",
    RankEnum.master: "alpha",
    RankEnum.legend: "alpha",
}
# overkill: a squad far above the target's rank costs more, by how many
# tiers it is above the matching one (Alpha on a Novice: 3 -> x2)
OVERKILL_MULTIPLIERS = (1.0, 1.25, 1.5, 2.0)


class LocationMode(StrEnum):
    """Where the squad first spawns; Follow is a flag on top of any mode."""

    current_map = "current"
    next_map = "next"
    specific_map = "map"


# the squad keeps hunting across map changes until wiped out
FOLLOW_MULTIPLIER = 2.5

UNDERGROUND_MAPS = frozenset(
    {
        "jupiter_underground",
        "l03u_agr_underground",
        "l04u_labx18",
        "l08u_brainlab",
        "l10u_bunker",
        "l12u_control_monolith",
        "l12u_sarcofag",
        "l13u_warlab",
        "labx8",
    }
)
UNDERGROUND_MULTIPLIER = 0.70
POPULATED_MAPS = frozenset(
    {
        "l01_escape",
        "l02_garbage",
        "l03_agroprom",
        "l04_darkvalley",
        "l07_military",
        "l08_yantar",
        "l09_deadcity",
        "jupiter",
        "pripyat",  # Monolith's base
        "l05_bar",  # Rostok: refused by the default rule, players may drop it
    }
)
POPULATED_MAP_MULTIPLIER = 1.25
WILD_MAP_MULTIPLIERS = {
    "l12_stancia": 0.75,
    "l12_stancia_2": 0.75,
    "l06_rostok": 0.90,
    "zaton": 0.90,
}
# any other map, modded ones too
WILD_MAP_MULTIPLIER = 0.85


# how the hired faction feels about the target's real (not disguised)
# faction, from the factions' ideas, not the game's live relations, so the
# price is the same with every mod pack
HATED = 0.80  # happy to do it
ENEMY = 1.00
UNEASY = 1.10  # leave each other alone unless provoked
NEUTRAL = 1.35
ALLIED = 1.50  # same goals, not the same source
FRIEND = 2.00  # "every faction has bad apples": allowed, but costly
OWN = 2.00
CLOSE_KNIT = 3.50  # ISG: a few dozen men who never turn on each other
TARGET_ORDER = (
    "stalker",
    "dolg",
    "freedom",
    "csky",
    "ecolog",
    "army",
    "bandit",
    "killer",
    "renegade",
    "monolith",
    "greh",
    "isg",
)
# hired faction -> multipliers for each faction in TARGET_ORDER
# fmt: off
FEELING_ROWS = {
    "stalker": (OWN, NEUTRAL, NEUTRAL, NEUTRAL, FRIEND, ENEMY, ENEMY,
                NEUTRAL, ENEMY, ENEMY, ENEMY, ENEMY),
    "dolg": (NEUTRAL, OWN, HATED, HATED, FRIEND, FRIEND, HATED, ENEMY,
             HATED, HATED, HATED, HATED),
    "freedom": (NEUTRAL, HATED, OWN, NEUTRAL, NEUTRAL, ENEMY, NEUTRAL,
                NEUTRAL, HATED, HATED, HATED, ENEMY),
    "csky": (NEUTRAL, HATED, NEUTRAL, OWN, FRIEND, ENEMY, ENEMY, NEUTRAL,
             HATED, HATED, HATED, ENEMY),
    "ecolog": (FRIEND, FRIEND, FRIEND, FRIEND, OWN, FRIEND, NEUTRAL,
               NEUTRAL, NEUTRAL, ENEMY, ENEMY, ALLIED),
    "army": (HATED, FRIEND, HATED, HATED, FRIEND, OWN, HATED, HATED,
             HATED, HATED, HATED, HATED),
    "bandit": (HATED, HATED, ENEMY, ENEMY, HATED, HATED, OWN, ENEMY,
               FRIEND, ENEMY, ENEMY, ENEMY),
    "killer": (ENEMY, ENEMY, ENEMY, ENEMY, ENEMY, ENEMY, ENEMY, OWN,
               ENEMY, ENEMY, ENEMY, UNEASY),
    "renegade": (HATED, HATED, HATED, HATED, HATED, HATED, FRIEND, ENEMY,
                 OWN, ENEMY, ENEMY, ENEMY),
    "monolith": (HATED, HATED, HATED, HATED, HATED, HATED, HATED, HATED,
                 HATED, OWN, ALLIED, HATED),
    "greh": (HATED, HATED, HATED, HATED, HATED, HATED, HATED, HATED,
             HATED, ALLIED, OWN, HATED),
    "isg": (ENEMY, ENEMY, ENEMY, ENEMY, ALLIED, ENEMY, ENEMY, UNEASY,
            ENEMY, HATED, HATED, CLOSE_KNIT),
}
# fmt: on


@dataclass(frozen=True)
class BountyPrice:
    total: int
    # (what, multiplier) in the order they were applied
    breakdown: tuple[tuple[str, float], ...]
    capped: bool


def map_multiplier(map_id: str) -> float:
    if map_id in UNDERGROUND_MAPS:
        return UNDERGROUND_MULTIPLIER
    if map_id in POPULATED_MAPS:
        return POPULATED_MAP_MULTIPLIER
    return WILD_MAP_MULTIPLIERS.get(map_id, WILD_MAP_MULTIPLIER)


def reputation_multiplier(
    reputation: ReputationEnum, faction: str
) -> Optional[float]:
    row = REPUTATION_MULTIPLIERS.get(reputation)
    attitude = FACTION_ATTITUDES.get(faction)
    if row is None or attitude is None:
        return None
    return row[ATTITUDE_COLUMNS[attitude]]


def feeling_multiplier(faction: str, target_faction: str) -> Optional[float]:
    row = FEELING_ROWS.get(faction)
    if row is None or target_faction not in TARGET_ORDER:
        return None
    return row[TARGET_ORDER.index(target_faction)]


def overkill_multiplier(rank: RankEnum, tier: str) -> Optional[float]:
    matching = MATCHING_TIER.get(rank)
    if matching is None or tier not in TIERS_IN_ORDER:
        return None
    above = TIERS_IN_ORDER.index(tier) - TIERS_IN_ORDER.index(matching)
    return OVERKILL_MULTIPLIERS[max(above, 0)]


def calculate_price(
    *,
    rank: RankEnum,
    reputation: ReputationEnum,
    target_faction: str,
    map_id: str,
    faction: str,
    tier: str,
    size: int,
    mode: LocationMode,
    follow: bool = False,
    base_price: int = BASE_PRICE,
) -> Optional[BountyPrice]:
    """
    The price of one contract, or None when it can't be offered
    (unknown value, excluded map, size out of range). The target's rules
    can set their own base price.
    """
    if not isinstance(size, int) or not 1 <= size <= MAX_SIZE:
        return None
    if not isinstance(mode, LocationMode) or not isinstance(follow, bool):
        return None
    multipliers = (
        ("rank", RANK_MULTIPLIERS.get(rank)),
        ("reputation", reputation_multiplier(reputation, faction)),
        ("faction", FACTION_MULTIPLIERS.get(faction)),
        ("tier", TIER_MULTIPLIERS.get(tier)),
        ("map", map_multiplier(map_id)),
        ("standing", feeling_multiplier(faction, target_faction)),
        ("size", size / GROUP_SIZE),
        ("follow", FOLLOW_MULTIPLIER if follow else 1.0),
        ("overkill", overkill_multiplier(rank, tier)),
    )
    missing = [what for what, value in multipliers if value is None]
    if missing:
        logger.debug("No bounty price, missing: %s", missing)
        return None
    total = float(base_price)
    for _, value in multipliers:
        total *= value
    rounded = round(total)
    return BountyPrice(
        total=min(rounded, PRICE_CAP),
        breakdown=multipliers,
        capped=rounded > PRICE_CAP,
    )
