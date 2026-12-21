import hashlib
import logging
import random
import re
from functools import lru_cache
from typing import Optional

import inject

from pysaic.constants import PYSAIC_ICON_PLAYER, crcr_factions, pysaic_factions
from pysaic.enums import FactionsEnum

logger = logging.getLogger(__name__)
ICON_REGEXP = re.compile(
    r"^(?P<icon_type>crc_icon|pysaic_icon)_"
    r"(?P<actor>actor_\w+)_"
    r"(?P<icon_id>\d+)$"
)


@lru_cache()
def calculate_icon_based_on_faction_and_name(faction, nick):
    seed_value = int(hashlib.md5(nick.encode("utf-8")).hexdigest(), 16)

    local_random = random.Random(seed_value)

    count = crcr_factions.get(faction)
    if count:
        index = local_random.randint(
            1, crcr_factions[faction] + pysaic_factions[faction] + 1
        )
        if index <= crcr_factions[faction]:
            avatar_id = f"crc_icon_{faction}_{index}"
        else:
            index -= crcr_factions[faction]
            avatar_id = f"pysaic_icon_{faction}_{index}"
    else:
        logger.warning(
            "Faction %r is not defined in crcr_factions, using default avatar.",
            faction,
        )
        avatar_id = "crc_icon_unknown"

    return avatar_id


@lru_cache()
def parse_icon_id(
    avatar_id: str,
) -> tuple[Optional[str], Optional[str], Optional[int], bool]:
    icon_match = ICON_REGEXP.match(avatar_id)
    if not icon_match:
        logger.warning(
            "Current avatar %r does not match expected format.",
            avatar_id,
        )
        return None, None, None, False
    icon_type = icon_match.group("icon_type")
    static_faction_value = icon_match.group("actor")
    icon_id = int(icon_match.group("icon_id"))
    avatar_number = (
        icon_id + crcr_factions[static_faction_value]
        if icon_type == "pysaic_icon"
        else icon_id
    )
    logger.debug(
        "Parsed icon_id %r: type=%r, faction=%r, number=%d",
        avatar_id,
        icon_type,
        static_faction_value,
        avatar_number,
    )
    if avatar_number < 1:
        if icon_type == "crc_icon" and avatar_number > (
            crcr_factions.get(static_faction_value) or 0
        ):
            logger.warning(
                "Current crc avatar %r is out of range for faction %r, using default values",
                avatar_id,
                static_faction_value,
            )
            return icon_type, static_faction_value, avatar_number, False
        if icon_type == "pysaic_icon" and avatar_number > (
            pysaic_factions.get(static_faction_value) or 0
        ):
            logger.warning(
                "Current pysaic avatar %r is out of range for faction %r, using default values",
                avatar_id,
                static_faction_value,
            )
            icon_type = "crc_icon"
            static_faction_value = FactionsEnum.Loner.value
            avatar_number = 1
            return icon_type, static_faction_value, avatar_number, False
    return icon_type, static_faction_value, avatar_number, True


def avatar_of_other_player(avatar: Optional[str], faction, nick: str):
    """
    pysaic_icon_player names each player's OWN avatar texture, so if someone
    else sends it, our game would draw our avatar for them. They get their
    faction and nick based icon instead.
    """
    if avatar == PYSAIC_ICON_PLAYER:
        return calculate_icon_based_on_faction_and_name(faction, nick)
    return avatar


@lru_cache()
def is_icon_valid(avatar_id: Optional[str]) -> bool:
    if not isinstance(avatar_id, str):
        return False
    if avatar_id == PYSAIC_ICON_PLAYER:
        return True

    icon_type, static_faction_value, avatar_number, valid = parse_icon_id(
        avatar_id
    )
    if not valid:
        logger.warning(
            "Current avatar %r is invalid or out of range for faction %r.",
            avatar_id,
            static_faction_value,
        )
    return valid


@inject.autoparams()
def get_valid_icon_from_icon_id(avatar_id: str, state) -> tuple[str, str, int]:
    if avatar_id == PYSAIC_ICON_PLAYER:
        return "pysaic_icon", state.player.faction.value, 1
    icon_type, static_faction_value, avatar_number, valid = parse_icon_id(
        avatar_id
    )
    if not valid:
        logger.warning(
            "Current avatar %r is out of range for faction %r, using default values",
            avatar_id,
            static_faction_value,
        )
        icon_type = "crc_icon"
        static_faction_value = FactionsEnum.Loner.value
        avatar_number = 1
    return icon_type, static_faction_value, avatar_number
