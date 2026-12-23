"""
Bounty squads, phase 2: the price of a contract.

Always computed by the TARGET's app from its own game's info (zero trust):
a sender's claimed price is only compared with this one.
"""

import logging
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Optional

from pysaic.enums import RankEnum, ReputationEnum

logger = logging.getLogger(__name__)

# 4 ordinary men: about 10,000 RU each
BASE_PRICE = 40_000
PRICE_CAP = 10_000_000
GROUP_SIZE = 4
MAX_SIZE = 20
# numbers decide a fight: over 4 men every extra man costs more than the
# one before (8 men x2.64, 12 x4.66, 16 x6.96, 20 x9.52)
CROWD_POWER = 1.4

RANK_MULTIPLIERS = {
    RankEnum.novice: 0.5,
    RankEnum.trainee: 0.6,
    RankEnum.experienced: 0.8,
    RankEnum.professional: 1.0,
    RankEnum.veteran: 1.2,
    RankEnum.expert: 1.4,
    RankEnum.master: 1.75,
    RankEnum.legend: 1.8,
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
    ReputationEnum.st_reputation_terrible: (0.70, 0.75, 0.90),
    ReputationEnum.st_reputation_really_bad: (0.75, 0.80, 0.90),
    ReputationEnum.st_reputation_very_bad: (0.80, 0.85, 0.95),
    ReputationEnum.st_reputation_bad: (0.90, 0.90, 0.95),
    ReputationEnum.st_reputation_neutral: (1.00, 1.00, 1.00),
    ReputationEnum.st_reputation_good: (1.20, 1.15, 1.05),
    ReputationEnum.st_reputation_very_good: (1.40, 1.30, 1.10),
    ReputationEnum.st_reputation_really_good: (1.70, 1.50, 1.15),
    ReputationEnum.st_reputation_excellent: (2.00, 1.70, 1.20),
}
ATTITUDE_COLUMNS = {
    Attitude.lawful: 0,
    Attitude.neutral: 1,
    Attitude.criminal: 2,
}

FACTION_MULTIPLIERS = {
    "bandit": 0.80,
    "stalker": 0.90,
    "csky": 0.90,
    "renegade": 0.90,
    "ecolog": 1.00,
    "freedom": 1.00,
    "killer": 1.10,
    "dolg": 1.15,
    "army": 1.25,
    "monolith": 1.50,
    "greh": 1.50,
    "isg": 2.00,
}

TIER_MULTIPLIERS = {
    "novice": 0.8,
    "advanced": 1.0,
    "veteran": 1.2,
    "alpha": 1.5,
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
FOLLOW_MULTIPLIER = 1.6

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


class MapGroup(StrEnum):
    populated = "populated"
    underground = "underground"
    power_plant = "power_plant"
    quiet = "quiet"  # Zaton and Wild Territory
    other = "other"  # any other map, modded ones too; Next map too


QUIET_MAPS = {
    "l12_stancia": MapGroup.power_plant,
    "l12_stancia_2": MapGroup.power_plant,
    "l06_rostok": MapGroup.quiet,
    "zaton": MapGroup.quiet,
}
MAP_MULTIPLIERS = {
    MapGroup.populated: 1.10,
    MapGroup.underground: 0.85,
    MapGroup.power_plant: 0.90,
    MapGroup.quiet: 0.95,
    MapGroup.other: 0.95,
}


# how the hired faction feels about the target's real (not disguised)
# faction, from the factions' ideas, not the game's live relations, so the
# price is the same with every mod pack
HATED = "hated"  # happy to do it
ENEMY = "enemy"
UNEASY = "uneasy"  # leave each other alone unless provoked
NEUTRAL = "neutral"
ALLIED = "allied"  # same goals, not the same source
FRIEND = "friend"  # "every faction has bad apples": allowed, but costly
OWN = "own"
CLOSE_KNIT = "close_knit"  # ISG: a few dozen who never turn on each other
FEELING_MULTIPLIERS = {
    HATED: 0.70,
    ENEMY: 0.85,
    UNEASY: 1.00,
    NEUTRAL: 1.00,
    ALLIED: 1.40,
    FRIEND: 1.80,
    OWN: 1.80,
    CLOSE_KNIT: 2.20,
}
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
# hired faction -> how it feels about each faction in TARGET_ORDER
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


class Standing(StrEnum):
    """The game's own relation of the hired faction towards the target's
    real faction (Bounty/Info), on top of the table above when the price
    profile uses it."""

    hostile = "e"
    neutral = "n"
    friendly = "f"
    own = "o"


# liked in this game: dearer; hated: cheaper. Own faction is in the table.
RELATION_MULTIPLIERS = {
    Standing.hostile: 0.85,
    Standing.neutral: 1.00,
    Standing.friendly: 1.25,
    Standing.own: 1.00,
}


# a price profile can change every multiplier, within these limits
MULTIPLIER_LIMITS = (0.10, 10.0)
# a profile may want rank to matter much more, so it goes higher
RANK_LIMITS = (0.10, 100.0)
CAP_LIMITS = (1_000, PRICE_CAP)


@dataclass(frozen=True)
class PriceTables:
    """Every multiplier of a price profile; the defaults are the tables
    above. Values from a file are checked by bounty_price_profiles."""

    rank: dict = field(default_factory=lambda: dict(RANK_MULTIPLIERS))
    reputation: dict = field(
        default_factory=lambda: dict(REPUTATION_MULTIPLIERS)
    )
    faction: dict = field(default_factory=lambda: dict(FACTION_MULTIPLIERS))
    tier: dict = field(default_factory=lambda: dict(TIER_MULTIPLIERS))
    overkill: tuple = OVERKILL_MULTIPLIERS
    maps: dict = field(default_factory=lambda: dict(MAP_MULTIPLIERS))
    feelings: dict = field(default_factory=lambda: dict(FEELING_MULTIPLIERS))
    follow: float = FOLLOW_MULTIPLIER
    cap: int = PRICE_CAP
    # the game's relations as well (mod packs change them)
    use_relations: bool = True
    relations: dict = field(default_factory=lambda: dict(RELATION_MULTIPLIERS))


DEFAULT_TABLES = PriceTables()


@dataclass(frozen=True)
class BountyPrice:
    total: int
    # (what, multiplier) in the order they were applied
    breakdown: tuple[tuple[str, float], ...]
    capped: bool


def map_group(map_id: str) -> MapGroup:
    if map_id in UNDERGROUND_MAPS:
        return MapGroup.underground
    if map_id in POPULATED_MAPS:
        return MapGroup.populated
    return QUIET_MAPS.get(map_id, MapGroup.other)


def map_multiplier(map_id: str, tables: PriceTables = DEFAULT_TABLES) -> float:
    return tables.maps[map_group(map_id)]


def reputation_multiplier(
    reputation: ReputationEnum,
    faction: str,
    tables: PriceTables = DEFAULT_TABLES,
) -> Optional[float]:
    row = tables.reputation.get(reputation)
    attitude = FACTION_ATTITUDES.get(faction)
    if row is None or attitude is None:
        return None
    return row[ATTITUDE_COLUMNS[attitude]]


def feeling_multiplier(
    faction: str, target_faction: str, tables: PriceTables = DEFAULT_TABLES
) -> Optional[float]:
    row = FEELING_ROWS.get(faction)
    if row is None or target_faction not in TARGET_ORDER:
        return None
    return tables.feelings[row[TARGET_ORDER.index(target_faction)]]


def standing_multiplier(
    faction: str,
    target_faction: str,
    tables: PriceTables = DEFAULT_TABLES,
    relation: Optional[Standing] = None,
) -> Optional[float]:
    """How the hired faction feels about the target: the faction table,
    times the game's own relation when the profile uses it (unknown
    relation: the table alone)."""
    feeling = feeling_multiplier(faction, target_faction, tables)
    if feeling is None or not tables.use_relations or relation is None:
        return feeling
    return feeling * tables.relations.get(relation, 1.0)


def overkill_multiplier(
    rank: RankEnum, tier: str, tables: PriceTables = DEFAULT_TABLES
) -> Optional[float]:
    matching = MATCHING_TIER.get(rank)
    if matching is None or tier not in TIERS_IN_ORDER:
        return None
    above = TIERS_IN_ORDER.index(tier) - TIERS_IN_ORDER.index(matching)
    return tables.overkill[max(above, 0)]


def size_multiplier(size: int, already: int = 0) -> float:
    """What these men add on top of the hunters already after the target,
    so several small squads cost as much as one big one."""

    def crowd(men: int) -> float:
        groups = men / GROUP_SIZE
        return groups if groups <= 1 else groups**CROWD_POWER

    return round(crowd(already + size) - crowd(already), 2)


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
    tables: PriceTables = DEFAULT_TABLES,
    relation: Optional[Standing] = None,
    already: int = 0,
) -> Optional[BountyPrice]:
    """
    The price of one contract, or None when it can't be offered
    (unknown value, excluded map, size out of range). The target's rules
    can set their own base price, its price profile every multiplier.
    already: the hunters after the target before this squad.
    """
    if not isinstance(size, int) or not 1 <= size <= MAX_SIZE:
        return None
    if not isinstance(mode, LocationMode) or not isinstance(follow, bool):
        return None
    multipliers = (
        ("rank", tables.rank.get(rank)),
        ("reputation", reputation_multiplier(reputation, faction, tables)),
        ("faction", tables.faction.get(faction)),
        ("tier", tables.tier.get(tier)),
        ("map", map_multiplier(map_id, tables)),
        (
            "standing",
            standing_multiplier(faction, target_faction, tables, relation),
        ),
        ("size", size_multiplier(size, already)),
        ("follow", tables.follow if follow else 1.0),
        ("overkill", overkill_multiplier(rank, tier, tables)),
    )
    missing = [what for what, value in multipliers if value is None]
    if missing:
        logger.debug("No bounty price, missing: %s", missing)
        return None
    total = float(base_price)
    for _, value in multipliers:
        total *= value
    rounded = round(total)
    if rounded < 1:
        return None  # a profile's tiny multipliers can't make it free
    cap = min(tables.cap, PRICE_CAP)
    return BountyPrice(
        total=min(rounded, cap),
        breakdown=multipliers,
        capped=rounded > cap,
    )
