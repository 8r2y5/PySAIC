from unittest.mock import Mock

import pytest

from pysaic.controllers.ui.user_list import (
    OFFLINE_ICON,
    ONLINE_ICON,
    SURGE_ICON,
    UNDERGROUND_ICON,
    SortByNick,
)
from pysaic.entities import ChatUser
from pysaic.enums import FactionsEnum, SAICStateEnum


def _icon_for(state: SAICStateEnum, in_game: bool = True) -> str:
    chat_user = ChatUser(
        name="Alice",
        faction=FactionsEnum.Loner,
        in_game=in_game,
        afk=False,
        state=state,
        irc_mode="",
    )
    users_list = Mock()
    writer = SortByNick(Mock(), users_list, {"Alice": chat_user})
    writer.write()
    icon_text = users_list.insert.call_args_list[0].args[1]
    return icon_text.strip()


@pytest.mark.parametrize(
    ("state", "expected_icon"),
    [
        (SAICStateEnum.ok, ONLINE_ICON),
        (SAICStateEnum.emission, SURGE_ICON),
        (SAICStateEnum.psy_storm, SURGE_ICON),
        (SAICStateEnum.underground, UNDERGROUND_ICON),
    ],
)
def test_icon_for_state(state, expected_icon):
    assert _icon_for(state) == expected_icon


def test_offline_user_never_gets_hazard_icon():
    assert _icon_for(SAICStateEnum.psy_storm, in_game=False) == OFFLINE_ICON
