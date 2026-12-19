import logging
from dataclasses import field
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from functools import partial, wraps
from typing import List, NamedTuple, Self

from pysaic.enums import FactionsEnum, LocationEnum, NetworkDestroyReasonEnum

main_logger = logging.getLogger(__name__)


def provide_logger(func=None, *, name=None):
    if func is None:
        return partial(provide_logger, name=name)

    this_logger = main_logger.getChild(name)

    @wraps(func)
    def _wrapper(*args, **kwargs):
        return func(*args, **kwargs, logger=this_logger)

    return _wrapper


class Actor(NamedTuple):
    type: type[FactionsEnum]
    name: str
    in_game: bool = None


class ActorTimestamped(Actor):
    last_update: datetime = field(default_factory=lambda: datetime.now(UTC))


class DirectMessage(NamedTuple):
    sender: Actor
    receiver: str
    message: str
    in_file_id = "Query"

    @classmethod
    def from_line(cls, line):
        faction_str, author_name, receiver, message = line.split("/", 3)
        return cls(
            sender=Actor(
                type=FactionsEnum(faction_str),  # noqa
                name=author_name,
            ),
            receiver=receiver,
            message=message,
        )


class ChannelMessage(NamedTuple):
    sender: Actor
    message: str
    in_file_id = "Message"

    @classmethod
    @provide_logger(name="channel_message")
    def from_line(cls, nick, line, logger: logging.Logger):
        try:
            faction_str, message = line.split("/", 1)
        except ValueError:
            logger.exception("%r", line)
            raise
        return cls(
            sender=Actor(
                type=FactionsEnum(faction_str),  # noqa
                name=nick,
                in_game=True,
            ),
            message=message,
        )


class ConnectedUser(NamedTuple):
    name: str
    in_game: bool


class ConnectedUsers(NamedTuple):
    users: List[ConnectedUser]
    in_file_id = "Users"

    @classmethod
    @provide_logger(name="connected_users")
    def from_line(cls, line, logger: logging.Logger):
        users = []
        for user in line.split("/"):
            try:
                name, is_in_game = user.replace(" ", "").split("=")
            except Exception:
                logger.exception("%r", user)
                continue
            users.append(
                ConnectedUser(name=name, in_game=is_in_game == "True")
            )
        return cls(users=users)


class Information(NamedTuple):
    message: str
    in_file_id = "Information"

    @classmethod
    def from_line(cls, line):
        return cls(message=line)


class Handshake(NamedTuple):
    version: int
    handshake_id: str
    in_file_id = "Handshake"

    @classmethod
    def from_line(cls, value):
        try:
            version, handshake_id = value.split("/", 2)
        except ValueError:
            version = value
            handshake_id = "None"
        return cls(
            version=int(version),
            handshake_id=handshake_id,
        )


class Money(NamedTuple):
    amount: int
    in_file_id = "Money"

    @classmethod
    def from_line(cls, value):
        return cls(amount=int(value))


class Death(NamedTuple):
    user_actor: str
    location: str
    death_by: str
    meta: str
    # Smart terrain the player died near ("" when none, or an older script).
    region: str = ""
    in_file_id = "Death"

    @classmethod
    def from_line(cls, line):
        user_actor, location, death_by, rest = line.split("/", 3)
        meta, _, region = rest.partition("/")
        return cls(
            user_actor=user_actor,
            location=location,
            death_by=death_by,
            meta=meta,
            region=region.strip(),
        )


class ConnectionLost(NamedTuple):
    lost: bool
    reason: NetworkDestroyReasonEnum
    in_file_id = "ConnLost"

    @classmethod
    def from_line(cls, value):
        lost, reason = value.split("/", 1)
        return cls(
            lost=lost.lower() == "true",
            reason=NetworkDestroyReasonEnum(reason.lower()),
        )


class ActorStatus(NamedTuple):
    value: str
    in_file_id = "ActorStatus"

    @classmethod
    def from_line(cls, value):
        return cls(value=value)


class ChannelChange(NamedTuple):
    channel_description: str
    in_file_id = "ChannelChange"

    @classmethod
    def from_line(cls, value):
        return cls(channel_description=value)


class Location(NamedTuple):
    name: str
    in_file_id = "Location"

    @classmethod
    def from_line(cls, line):
        return cls(name=line)


class Region(NamedTuple):
    # smart terrain id the player is near, "" when none is in range
    name: str
    in_file_id = "Region"

    @classmethod
    def from_line(cls, line):
        return cls(name=line.strip())


class Achievement(NamedTuple):
    name: str
    game_enum: str
    in_file_id = "Achievement"

    @classmethod
    def from_line(cls, line):
        name, game_enum = line.split("/", 1)
        return cls(name=name.replace("_", " ").title(), game_enum=game_enum)


class Reputation(NamedTuple):
    value: str
    in_file_id = "Reputation"

    @classmethod
    def from_line(cls, line):
        return cls(value=line)


class Rank(NamedTuple):
    value: str
    in_file_id = "Rank"

    @classmethod
    def from_line(cls, line):
        return cls(value=line)


class Away(NamedTuple):
    """The game is unloading the player (loading a save or changing map)."""

    in_file_id = "Away"


class AFK(NamedTuple):
    value: str
    in_file_id = "AFK"

    @classmethod
    def from_line(cls, line):
        return cls(value=line)


class ItemPart(NamedTuple):
    item_id: str
    condition: Decimal
    estimated_value: Decimal


class ItemUpgrade(NamedTuple):
    item_id: str
    value: Decimal


class AttachmentEnum(StrEnum):
    grenade_launcher = "gl"
    silencer = "sn"
    scope = "s"


class ItemAttachment(NamedTuple):
    item_id: str
    attachment_type: type[AttachmentEnum]
    value: Decimal


class InventoryItem(NamedTuple):
    item_id: str
    game_id: str
    condition: Decimal
    amount: int
    amount_type: str
    estimated_value: Decimal
    parts: list[ItemPart]
    upgrades: list[ItemUpgrade]
    attachments: list[ItemAttachment]
    is_equipped: bool
    in_file_id = "InventoryItem"

    @classmethod
    def from_line(cls, line):
        (
            item_id,
            game_id,
            condition,
            amount,
            amount_type,
            estimated_value,
            parts_string,
            upgrade_string,
            attachments_string,
            is_equipped,
        ) = line.split("/", 9)
        # NOTE: loop variables must not reuse item_id/condition/
        # estimated_value, those belong to the item itself.
        parts = []
        if parts_string != "none":
            for part_string in parts_string.split("|"):
                part_id, part_condition, part_value = part_string.split(":", 2)
                parts.append(
                    ItemPart(
                        item_id=part_id,
                        condition=round(Decimal(part_condition), 2),
                        estimated_value=Decimal(part_value),
                    )
                )

        upgrades = []
        if upgrade_string != "none":
            for upgrade_entry in upgrade_string.split("|"):
                upgrade_id, upgrade_value = upgrade_entry.split(":", 1)
                upgrades.append(
                    ItemUpgrade(
                        item_id=upgrade_id,
                        value=Decimal(upgrade_value),
                    )
                )

        attachments = []
        if attachments_string != "none":
            # game format: "<type>:<section>:<cost>", type is s / sn / gl
            for attachment_string in attachments_string.split("|"):
                (
                    attachment_type,
                    attachment_id,
                    attachment_value,
                ) = attachment_string.split(":", 2)
                attachments.append(
                    ItemAttachment(
                        item_id=attachment_id,
                        attachment_type=AttachmentEnum(attachment_type),
                        value=Decimal(attachment_value),
                    )
                )

        return cls(
            item_id=item_id,
            game_id=game_id,
            condition=round(Decimal(condition), 2),
            amount=int(amount),
            amount_type=amount_type,
            estimated_value=Decimal(estimated_value),
            parts=parts,
            upgrades=upgrades,
            attachments=attachments,
            is_equipped=is_equipped.strip().lower() == "true",
        )


class InventoryStart(NamedTuple):
    in_file_id = "InventoryStart"


class InventoryEnd(NamedTuple):
    in_file_id = "InventoryEnd"


class Item(NamedTuple):
    game_id: str
    location: LocationEnum
    item_name: str
    in_file_id = "Item"

    @classmethod
    def from_line(cls, line: str) -> Self:
        game_id, map_id, item_name = line.split("/", 2)
        return cls(
            game_id=game_id, location=LocationEnum[map_id], item_name=item_name
        )


class ArtifactFound(Item):
    in_file_id = "ArtifactFound"


class Text(NamedTuple):
    content: str
    in_file_id = "Text"

    @classmethod
    def from_line(cls, line: str) -> Self:
        return cls(content=line)


class Error(Text):
    pass
