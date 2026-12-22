"""
Bounty price profiles: every multiplier of the bounty price, set by the
hunted player for their own game (the price is always worked out by the
target's app, so it only changes what squads sent after them cost).

"Default" is built in and read-only (bounty_pricing's tables). Each own
profile is one YAML file in BOUNTY_PRICES_PATH named after it, so it can be
shared or shipped by a mod pack without touching config.yml; it holds only
numbers. The profile in use is config.bounty_price_profile.

A file is never trusted: unknown keys are ignored, a missing or broken
value takes the default, every multiplier is clamped to MULTIPLIER_LIMITS
(rank to RANK_LIMITS) and the cap to CAP_LIMITS.
"""

import logging
import re
from pathlib import Path
from typing import Optional

import yaml

from pysaic.settings import BOUNTY_PRICES_PATH
from pysaic.use_cases.bounty_pricing import (
    CAP_LIMITS,
    DEFAULT_TABLES,
    MULTIPLIER_LIMITS,
    RANK_LIMITS,
    PriceTables,
)

logger = logging.getLogger(__name__)

DEFAULT_PROFILE = "Default"
MAX_PROFILES = 20
MAX_PROFILE_NAME = 32
MAX_FILE_SIZE = 16_000
EXTENSION = ".yml"
# a profile name is a file name: letters, digits, spaces and - _ ( )
NAME_PATTERN = re.compile(r"^[0-9A-Za-z_()\- ]+$")


def valid_profile_name(name) -> bool:
    return (
        isinstance(name, str)
        and 0 < len(name) <= MAX_PROFILE_NAME
        and name == name.strip()
        and bool(NAME_PATTERN.match(name))
        and name.casefold() != DEFAULT_PROFILE.casefold()
    )


def clamp_multiplier(
    value, default: float, limits: tuple = MULTIPLIER_LIMITS
) -> float:
    """A number from a file or a box -> a multiplier within the limits,
    two decimals (as the sender sees it); anything else -> default."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    if value != value:  # NaN
        return default
    low, high = limits
    return round(min(max(float(value), low), high), 2)


def clamp_cap(value) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULT_TABLES.cap
    if value != value:
        return DEFAULT_TABLES.cap
    low, high = CAP_LIMITS
    return int(min(max(value, low), high))


def _table(
    raw, defaults: dict, key_name, limits: tuple = MULTIPLIER_LIMITS
) -> dict:
    """{key: number} from a file, keyed like the defaults."""
    raw = raw if isinstance(raw, dict) else {}
    return {
        key: clamp_multiplier(raw.get(key_name(key)), default, limits)
        for key, default in defaults.items()
    }


def tables_from_dict(data) -> PriceTables:
    data = data if isinstance(data, dict) else {}
    reputation_raw = data.get("reputation")
    reputation_raw = reputation_raw if isinstance(reputation_raw, dict) else {}
    reputation = {}
    for key, defaults in DEFAULT_TABLES.reputation.items():
        row = reputation_raw.get(key.name)
        row = row if isinstance(row, list) and len(row) == 3 else []
        reputation[key] = tuple(
            clamp_multiplier(row[index] if row else None, default)
            for index, default in enumerate(defaults)
        )
    overkill_raw = data.get("overkill")
    overkill_raw = (
        overkill_raw
        if isinstance(overkill_raw, list)
        and len(overkill_raw) == len(DEFAULT_TABLES.overkill)
        else [None] * len(DEFAULT_TABLES.overkill)
    )
    return PriceTables(
        rank=_table(
            data.get("rank"),
            DEFAULT_TABLES.rank,
            lambda key: key.name,
            RANK_LIMITS,
        ),
        reputation=reputation,
        faction=_table(data.get("faction"), DEFAULT_TABLES.faction, str),
        tier=_table(data.get("squad"), DEFAULT_TABLES.tier, str),
        overkill=tuple(
            clamp_multiplier(value, default)
            for value, default in zip(
                overkill_raw, DEFAULT_TABLES.overkill, strict=True
            )
        ),
        maps=_table(data.get("map"), DEFAULT_TABLES.maps, str),
        feelings=_table(data.get("feeling"), DEFAULT_TABLES.feelings, str),
        follow=clamp_multiplier(data.get("follow"), DEFAULT_TABLES.follow),
        cap=clamp_cap(data.get("cap")),
        use_relations=(
            data["game_relations"]
            if isinstance(data.get("game_relations"), bool)
            else DEFAULT_TABLES.use_relations
        ),
        relations=_table(
            data.get("relation"), DEFAULT_TABLES.relations, lambda k: k.name
        ),
    )


def tables_to_dict(tables: PriceTables) -> dict:
    return {
        "cap": tables.cap,
        "rank": {key.name: value for key, value in tables.rank.items()},
        "reputation": {
            key.name: list(row) for key, row in tables.reputation.items()
        },
        "faction": {str(key): value for key, value in tables.faction.items()},
        "squad": {str(key): value for key, value in tables.tier.items()},
        "overkill": list(tables.overkill),
        "map": {str(key): value for key, value in tables.maps.items()},
        "feeling": {str(key): value for key, value in tables.feelings.items()},
        "follow": tables.follow,
        "game_relations": tables.use_relations,
        "relation": {
            key.name: value for key, value in tables.relations.items()
        },
    }


def profile_path(name: str, folder: Path = BOUNTY_PRICES_PATH) -> Path:
    return folder / f"{name}{EXTENSION}"


def load_profile(
    name: str, folder: Path = BOUNTY_PRICES_PATH
) -> Optional[PriceTables]:
    """One profile's file, or None when it is missing or unreadable."""
    if not valid_profile_name(name):
        return None
    path = profile_path(name, folder)
    try:
        if path.stat().st_size > MAX_FILE_SIZE:
            logger.warning("Bounty price file too big: %s", path.name)
            return None
        with path.open(encoding="utf-8") as file:
            data = yaml.safe_load(file)
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError, yaml.YAMLError) as error:
        logger.warning("Bad bounty price file %s: %s", path.name, error)
        return None
    return tables_from_dict(data)


def load_profiles(folder: Path = BOUNTY_PRICES_PATH) -> dict[str, PriceTables]:
    """Default first, then the files in the folder (sorted by name)."""
    profiles = {DEFAULT_PROFILE: DEFAULT_TABLES}
    try:
        names = sorted(path.stem for path in folder.glob(f"*{EXTENSION}"))
    except OSError:
        return profiles
    for name in names:
        if len(profiles) > MAX_PROFILES:
            break
        tables = load_profile(name, folder)
        if tables is not None:
            profiles[name] = tables
    return profiles


def save_profile(
    name: str, tables: PriceTables, folder: Path = BOUNTY_PRICES_PATH
) -> bool:
    if not valid_profile_name(name):
        return False
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with profile_path(name, folder).open("w", encoding="utf-8") as file:
            yaml.safe_dump(tables_to_dict(tables), file, sort_keys=False)
    except OSError as error:
        logger.warning("Can't save bounty price profile %s: %s", name, error)
        return False
    return True


def delete_profile(name: str, folder: Path = BOUNTY_PRICES_PATH) -> bool:
    if not valid_profile_name(name):
        return False
    try:
        profile_path(name, folder).unlink(missing_ok=True)
    except OSError as error:
        logger.warning("Can't delete bounty price profile %s: %s", name, error)
        return False
    return True


def rename_profile(
    old: str, new: str, folder: Path = BOUNTY_PRICES_PATH
) -> bool:
    if not (valid_profile_name(old) and valid_profile_name(new)):
        return False
    try:
        profile_path(old, folder).rename(profile_path(new, folder))
    except OSError as error:
        logger.warning("Can't rename bounty price profile %s: %s", old, error)
        return False
    return True


def active_name(config, profiles: dict[str, PriceTables]) -> str:
    name = getattr(config, "bounty_price_profile", "")
    return name if name in profiles else DEFAULT_PROFILE


def active_tables(config, folder: Path = BOUNTY_PRICES_PATH) -> PriceTables:
    """The multipliers in use; Default when the chosen file is gone."""
    name = getattr(config, "bounty_price_profile", "")
    return load_profile(name, folder) or DEFAULT_TABLES
