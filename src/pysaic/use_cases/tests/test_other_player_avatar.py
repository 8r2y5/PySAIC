"""
pysaic_icon_player is each player's own avatar texture: it must never be
sent to, or taken from, other players.
"""

from unittest.mock import Mock

from pysaic.constants import PYSAIC_ICON_PLAYER
from pysaic.entities import ChatUser
from pysaic.enums import AvatarEnum, FactionsEnum
from pysaic.state import State
from pysaic.use_cases.avatar import (
    avatar_of_other_player,
    calculate_icon_based_on_faction_and_name,
)


def test_someone_elses_player_avatar_becomes_their_faction_icon():
    expected = calculate_icon_based_on_faction_and_name("dolg", "Kovboy")

    avatar = avatar_of_other_player(PYSAIC_ICON_PLAYER, "dolg", "Kovboy")

    assert avatar == expected
    assert avatar != PYSAIC_ICON_PLAYER


def test_normal_avatars_are_kept():
    assert avatar_of_other_player("crc_icon_dolg_3", "dolg", "Kovboy") == (
        "crc_icon_dolg_3"
    )


def test_automatic_avatar_follows_faction_and_nick():
    user = ChatUser("Kovboy", faction=FactionsEnum.Duty)
    assert user.avatar == calculate_icon_based_on_faction_and_name(
        "actor_dolg", "Kovboy"
    )

    user.faction = FactionsEnum.Freedom
    user.name = "Szeryf"

    assert user.avatar == calculate_icon_based_on_faction_and_name(
        "actor_freedom", "Szeryf"
    )


def test_received_automatic_avatar_follows_a_faction_change():
    user = ChatUser("Kovboy", faction=FactionsEnum.Duty)
    user.avatar = calculate_icon_based_on_faction_and_name(
        "actor_dolg", "Kovboy"
    )

    user.faction = FactionsEnum.Freedom

    assert user.picked_avatar is None
    assert user.avatar == calculate_icon_based_on_faction_and_name(
        "actor_freedom", "Kovboy"
    )


def test_picked_avatar_stays_when_faction_changes():
    user = ChatUser(
        "Kovboy", faction=FactionsEnum.Duty, avatar="crc_icon_actor_dolg_5"
    )

    user.faction = FactionsEnum.Freedom

    assert user.avatar == "crc_icon_actor_dolg_5"


def test_we_never_send_our_own_texture_name():
    config = Mock()
    config.nick = "me"
    config.avatar = AvatarEnum.static
    config.current_avatar = PYSAIC_ICON_PLAYER
    state = State(config)

    assert state.player.get_avatar() != PYSAIC_ICON_PLAYER
    assert state.player.get_avatar(myself=True) == PYSAIC_ICON_PLAYER
