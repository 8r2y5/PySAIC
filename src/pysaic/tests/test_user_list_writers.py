"""Tests for what each user list sort order writes into the list widget."""

from types import SimpleNamespace

import pytest

from pysaic.config import InGameUserDisplayOrderEnum
from pysaic.controllers.ui.user_list import (
    OFFLINE_ICON,
    ONLINE_ICON,
    SURGE_ICON,
    UNDERGROUND_ICON,
    USER_LIST_ORDERS,
    SortByFaction,
    SortByFactionCounter,
    SortByNick,
    SortByOnlineStatus,
    get_faction_tag,
)
from pysaic.entities import ChatUser
from pysaic.enums import FactionsEnum, SAICStateEnum


class RecordingUsersList:
    """Stands in for the Tk Text widget and records every insert."""

    def __init__(self):
        self.inserts: list[tuple[str, str]] = []

    def insert(self, index, text, tag):
        self.inserts.append((text, tag))

    @property
    def text(self) -> str:
        return "".join(text for text, _tag in self.inserts)

    @property
    def lines(self) -> list[str]:
        return self.text.split("\n")


def make_config(enable_irc_user_display: bool = False):
    return SimpleNamespace(enable_irc_user_display=enable_irc_user_display)


def make_user(name: str, **fields) -> ChatUser:
    fields.setdefault("faction", FactionsEnum.Loner)
    fields.setdefault("in_game", True)
    faction = fields.pop("faction")
    # ChatUser builds its avatar from the faction, so it can't be created
    # without one; the list still has to cope with a missing faction
    chat_user = ChatUser(
        name=name, faction=faction or FactionsEnum.Loner, **fields
    )
    chat_user.faction = faction
    return chat_user


def write_users(writer_class, chat_users, config=None) -> RecordingUsersList:
    users_list = RecordingUsersList()
    users = {chat_user.name: chat_user for chat_user in chat_users}
    writer = writer_class(config or make_config(), users_list, users)
    writer.write()
    return users_list


# --- get_faction_tag ---------------------------------------------------------


def test_faction_tag_is_faction_name():
    assert get_faction_tag(FactionsEnum.Clear_Sky) == "Clear_Sky"


def test_missing_faction_is_anonymous():
    assert get_faction_tag(None) == "Anonymous"


# --- one user line -----------------------------------------------------------


def test_online_user_line():
    users_list = write_users(SortByNick, [make_user("Bob", in_game=True)])
    assert users_list.inserts == [
        (f" {ONLINE_ICON} ", "online"),
        ("Bob", "Loner"),
    ]


def test_offline_user_line():
    users_list = write_users(SortByNick, [make_user("Bob", in_game=False)])
    assert users_list.inserts[0] == (f" {OFFLINE_ICON} ", "offline")


@pytest.mark.parametrize(
    ("in_game", "expected_icon"),
    [(True, ONLINE_ICON), (False, OFFLINE_ICON)],
)
def test_afk_user_gets_afk_tag_but_keeps_icon(in_game, expected_icon):
    users_list = write_users(
        SortByNick,
        [make_user("Bob", in_game=in_game, afk=True)],
    )
    assert users_list.inserts[0] == (f" {expected_icon} ", "afk")


@pytest.mark.parametrize(
    ("state", "expected_tag", "expected_icon"),
    [
        (SAICStateEnum.emission, "emission", SURGE_ICON),
        (SAICStateEnum.psy_storm, "emission", SURGE_ICON),
        (SAICStateEnum.underground, "underground", UNDERGROUND_ICON),
    ],
)
def test_hazard_state_uses_its_theme_colour(
    state, expected_tag, expected_icon
):
    """The "emission" tag has the theme's Surge colour, "underground" the
    theme's Underground colour (see ui/utils.py)."""
    users_list = write_users(SortByNick, [make_user("Bob", state=state)])
    assert users_list.inserts[0] == (f" {expected_icon} ", expected_tag)


def test_hazard_colour_wins_over_afk():
    users_list = write_users(
        SortByNick,
        [make_user("Bob", afk=True, state=SAICStateEnum.psy_storm)],
    )
    assert users_list.inserts[0] == (f" {SURGE_ICON} ", "emission")


def test_offline_user_ignores_hazard_state():
    users_list = write_users(
        SortByNick,
        [make_user("Bob", in_game=False, state=SAICStateEnum.psy_storm)],
    )
    assert users_list.inserts[0] == (f" {OFFLINE_ICON} ", "offline")


def test_nick_is_tagged_with_faction():
    users_list = write_users(
        SortByNick,
        [make_user("Bob", faction=FactionsEnum.Duty)],
    )
    assert users_list.inserts[1] == ("Bob", "Duty")


def test_irc_mode_prefix_shown_when_enabled():
    users_list = write_users(
        SortByNick,
        [make_user("Bob", irc_mode="@")],
        config=make_config(enable_irc_user_display=True),
    )
    assert users_list.inserts[1] == ("@Bob", "Loner")


def test_irc_mode_prefix_hidden_when_disabled():
    users_list = write_users(
        SortByNick,
        [make_user("Bob", irc_mode="@")],
        config=make_config(enable_irc_user_display=False),
    )
    assert users_list.inserts[1] == ("Bob", "Loner")


def test_each_user_on_own_line_without_trailing_newline():
    users_list = write_users(SortByNick, [make_user("Bob"), make_user("Eve")])
    assert users_list.text == f" {ONLINE_ICON} Bob\n {ONLINE_ICON} Eve"


def test_empty_user_list_writes_nothing():
    for writer_class in USER_LIST_ORDERS.values():
        assert write_users(writer_class, []).inserts == []


# --- sort orders -------------------------------------------------------------


def nick_order(users_list: RecordingUsersList) -> list[str]:
    return [
        line.split(" ", 2)[2]
        for line in users_list.lines
        if line.startswith(" ")
    ]


MIXED_USERS = [
    make_user("charlie", in_game=False),
    make_user("Bob", in_game=True),
    make_user("alice", in_game=False),
    make_user("Dave", in_game=True),
]


def test_alphabetical_ignores_case():
    users_list = write_users(SortByNick, MIXED_USERS)
    assert nick_order(users_list) == ["alice", "Bob", "charlie", "Dave"]


def test_online_first_then_alphabetical():
    users_list = write_users(SortByOnlineStatus, MIXED_USERS)
    assert nick_order(users_list) == ["Bob", "Dave", "alice", "charlie"]


def test_group_by_faction_and_name():
    chat_users = [
        make_user("Zed", faction=FactionsEnum.Loner),
        make_user("alice", faction=FactionsEnum.Loner),
        make_user("Eve", faction=FactionsEnum.Duty),
        make_user("Bob", faction=None),
    ]
    users_list = write_users(SortByFaction, chat_users)
    # biggest faction first, nicks alphabetical inside each faction; no
    # faction counts as Anonymous, which always goes last
    assert nick_order(users_list) == ["alice", "Zed", "Eve", "Bob"]
    assert ("Bob", "Anonymous") in users_list.inserts


def test_group_by_faction_and_name_anonymous_always_last():
    chat_users = [
        make_user("alice", faction=FactionsEnum.Anonymous),
        make_user("Bob", faction=FactionsEnum.Bandit),
        make_user("Zed", faction=FactionsEnum.SIN),
    ]
    users_list = write_users(SortByFaction, chat_users)
    assert nick_order(users_list) == ["Bob", "Zed", "alice"]


# --- group by faction with counter: headers ----------------------------------


def test_counter_mode_writes_header_per_faction():
    chat_users = [
        make_user("Bob", faction=FactionsEnum.Clear_Sky),
        make_user("Eve", faction=FactionsEnum.Clear_Sky),
        make_user("Dave", faction=FactionsEnum.Duty),
    ]
    users_list = write_users(SortByFactionCounter, chat_users)
    assert users_list.lines == [
        "Clear Sky (2)",
        f" {ONLINE_ICON} Bob",
        f" {ONLINE_ICON} Eve",
        "Duty (1)",
        f" {ONLINE_ICON} Dave",
    ]


def test_counter_header_tags():
    users_list = write_users(
        SortByFactionCounter,
        [make_user("Bob", faction=FactionsEnum.Clear_Sky)],
    )
    assert users_list.inserts[:2] == [
        ("Clear Sky", "Clear_Sky"),
        (" (1)", "Text"),
    ]


def test_counter_mode_bigger_faction_first():
    chat_users = [
        make_user("Dave", faction=FactionsEnum.Duty),
        make_user("Eve", faction=FactionsEnum.Freedom),
        make_user("Zed", faction=FactionsEnum.Freedom),
    ]
    users_list = write_users(SortByFactionCounter, chat_users)
    headers = [line for line in users_list.lines if not line.startswith(" ")]
    assert headers == ["Freedom (2)", "Duty (1)"]


def test_counter_mode_anonymous_always_last():
    chat_users = [
        make_user("alice", faction=FactionsEnum.Anonymous),
        make_user("Bob", faction=FactionsEnum.Anonymous),
        make_user("charlie", faction=FactionsEnum.Anonymous),
        make_user("Eve", faction=FactionsEnum.Freedom),
        make_user("Zed", faction=FactionsEnum.Freedom),
        make_user("Dave", faction=FactionsEnum.Duty),
    ]
    users_list = write_users(SortByFactionCounter, chat_users)
    headers = [line for line in users_list.lines if not line.startswith(" ")]
    # Anonymous is the biggest group here, but it is only a placeholder
    assert headers == ["Freedom (2)", "Duty (1)", "Anonymous (3)"]


def test_group_by_faction_biggest_first_even_if_offline():
    chat_users = [
        make_user("Average", faction=FactionsEnum.Mercenary, in_game=False),
        make_user("Kase", faction=FactionsEnum.Mercenary, in_game=False),
        make_user("Tomas", faction=FactionsEnum.Mercenary, in_game=False),
        make_user("brzys", faction=FactionsEnum.SIN, in_game=True),
        make_user("Murmur", faction=FactionsEnum.SIN, in_game=True),
    ]
    users_list = write_users(SortByFaction, chat_users)
    assert nick_order(users_list) == [
        "Average",
        "Kase",
        "Tomas",
        "brzys",
        "Murmur",
    ]


def test_counter_mode_most_online_first():
    chat_users = [
        make_user("Average", faction=FactionsEnum.Mercenary, in_game=False),
        make_user("Kase", faction=FactionsEnum.Mercenary, in_game=False),
        make_user("Tomas", faction=FactionsEnum.Mercenary, in_game=False),
        make_user("brzys", faction=FactionsEnum.SIN, in_game=True),
    ]
    users_list = write_users(SortByFactionCounter, chat_users)
    headers = [line for line in users_list.lines if not line.startswith(" ")]
    # SIN is smaller, but has a player in game
    assert headers == ["SIN (1)", "Mercenary (3)"]


def test_counter_mode_same_online_bigger_faction_first():
    chat_users = [
        make_user("alice", faction=FactionsEnum.Duty, in_game=True),
        make_user("Bob", faction=FactionsEnum.Duty, in_game=True),
        make_user("Dave", faction=FactionsEnum.Freedom, in_game=True),
        make_user("Eve", faction=FactionsEnum.Freedom, in_game=True),
        make_user("Zed", faction=FactionsEnum.Freedom, in_game=False),
    ]
    users_list = write_users(SortByFactionCounter, chat_users)
    headers = [line for line in users_list.lines if not line.startswith(" ")]
    assert headers == ["Freedom (3)", "Duty (2)"]


def test_counter_mode_three_online_beats_two_online_one_offline():
    chat_users = [
        make_user("alice", faction=FactionsEnum.Duty, in_game=True),
        make_user("Bob", faction=FactionsEnum.Duty, in_game=True),
        make_user("Carl", faction=FactionsEnum.Duty, in_game=False),
        make_user("Dave", faction=FactionsEnum.Freedom, in_game=True),
        make_user("Eve", faction=FactionsEnum.Freedom, in_game=True),
        make_user("Zed", faction=FactionsEnum.Freedom, in_game=True),
    ]
    users_list = write_users(SortByFactionCounter, chat_users)
    headers = [line for line in users_list.lines if not line.startswith(" ")]
    assert headers == ["Freedom (3)", "Duty (3)"]


def test_counter_mode_same_online_and_size_falls_back_to_name():
    chat_users = [
        make_user("Popov", faction=FactionsEnum.Renegade, in_game=True),
        make_user("krem", faction=FactionsEnum.Bandit, in_game=True),
    ]
    users_list = write_users(SortByFactionCounter, chat_users)
    headers = [line for line in users_list.lines if not line.startswith(" ")]
    assert headers == ["Bandit (1)", "Renegade (1)"]


def test_counter_mode_afk_player_in_game_counts_as_online():
    chat_users = [
        make_user("krem", faction=FactionsEnum.Clear_Sky, afk=True),
        make_user("Popov", faction=FactionsEnum.Bandit, in_game=False),
    ]
    users_list = write_users(SortByFactionCounter, chat_users)
    headers = [line for line in users_list.lines if not line.startswith(" ")]
    assert headers == ["Clear Sky (1)", "Bandit (1)"]


SCREENSHOT_USERS = [
    make_user("Blyat", faction=FactionsEnum.Loner, in_game=True),
    make_user("Mad_Max_RW", faction=FactionsEnum.Loner, in_game=True),
    make_user("Uklejamini357", faction=FactionsEnum.Loner, in_game=False),
    make_user(
        "Average_Money_Enjoyer", faction=FactionsEnum.Mercenary, in_game=False
    ),
    make_user("Kase_Closed", faction=FactionsEnum.Mercenary, in_game=False),
    make_user("TomasaurusREKT", faction=FactionsEnum.Mercenary, in_game=False),
    make_user("Petar_Sakharov", faction=FactionsEnum.Ecologist, in_game=False),
    make_user("Valik_Pumpkin", faction=FactionsEnum.Ecologist, in_game=False),
    make_user("brzys", faction=FactionsEnum.SIN, in_game=True),
    make_user("Murmur", faction=FactionsEnum.SIN, in_game=False),
    make_user(
        "krem4900___", faction=FactionsEnum.Bandit, in_game=True, afk=True
    ),
    make_user("Popov", faction=FactionsEnum.Clear_Sky, in_game=False),
    make_user("Milorad_Ulemek", faction=FactionsEnum.Renegade, in_game=True),
    make_user(
        "TomasaurusREKT_Mobile", faction=FactionsEnum.Anonymous, in_game=False
    ),
]


def test_counter_mode_order_from_bug_report():
    """The list from Krzys's screenshot, most players in game first."""
    users_list = write_users(SortByFactionCounter, SCREENSHOT_USERS)
    headers = [line for line in users_list.lines if not line.startswith(" ")]
    assert headers == [
        "Loner (3)",
        "SIN (2)",
        "Bandit (1)",
        "Renegade (1)",
        "Mercenary (3)",
        "Ecologist (2)",
        "Clear Sky (1)",
        "Anonymous (1)",
    ]


def test_online_first_mode_has_no_groups():
    users_list = write_users(SortByOnlineStatus, SCREENSHOT_USERS)
    assert nick_order(users_list)[:6] == [
        "Blyat",
        "brzys",
        "krem4900___",
        "Mad_Max_RW",
        "Milorad_Ulemek",
        "Average_Money_Enjoyer",
    ]
    assert all(line.startswith(" ") for line in users_list.lines)


def test_counter_mode_online_first_inside_faction():
    chat_users = [
        make_user("alice", in_game=False),
        make_user("Zed", in_game=True),
    ]
    users_list = write_users(SortByFactionCounter, chat_users)
    assert users_list.lines == [
        "Loner (2)",
        f" {ONLINE_ICON} Zed",
        f" {OFFLINE_ICON} alice",
    ]


def test_counter_mode_user_without_faction_goes_under_anonymous():
    users_list = write_users(
        SortByFactionCounter, [make_user("Bob", faction=None)]
    )
    assert users_list.lines == ["Anonymous (1)", f" {ONLINE_ICON} Bob"]


# --- sort order map ----------------------------------------------------------


def test_every_sort_order_has_a_writer():
    assert set(USER_LIST_ORDERS) == set(InGameUserDisplayOrderEnum)


def test_faction_mode_headers_have_no_counter():
    chat_users = [
        make_user("Bob", faction=FactionsEnum.Duty),
        make_user("Eve", faction=FactionsEnum.Freedom),
        make_user("Zed", faction=FactionsEnum.Freedom),
    ]
    users_list = write_users(SortByFaction, chat_users)
    assert users_list.lines == [
        "Freedom",
        f" {ONLINE_ICON} Eve",
        f" {ONLINE_ICON} Zed",
        "Duty",
        f" {ONLINE_ICON} Bob",
    ]


def test_faction_mode_online_first_inside_faction():
    chat_users = [
        make_user("alice", in_game=False),
        make_user("Zed", in_game=True),
    ]
    users_list = write_users(SortByFaction, chat_users)
    assert nick_order(users_list) == ["Zed", "alice"]


def test_screenshot_users_give_different_lists_per_sort_order():
    """Krzys's report: every Sort order showed the same list."""
    lists = {
        sort_order: write_users(writer_class, SCREENSHOT_USERS).lines
        for sort_order, writer_class in USER_LIST_ORDERS.items()
    }
    assert len({tuple(lines) for lines in lists.values()}) == len(lists)
