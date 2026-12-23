"""IRC NICK: the old nick must never stay on the user lists."""

from unittest.mock import Mock, patch

import pytest
from irclib.parser import Message

from pysaic.entities import (
    ChatUser,
    IncomingEvent,
    IrcEvent,
    IrcUser,
    OutgoingQueue,
)
from pysaic.enums import FactionsEnum, IrcEvents
from pysaic.handlers import handle_welcome_message
from pysaic.router.irc_event_router import IrcEventRouter
from pysaic.use_cases.avatar import calculate_icon_based_on_faction_and_name

IRC = "pysaic.router.irc_event_router"


def nick_event(old_nick, new_nick):
    return IncomingEvent(
        author=IrcUser(nick=old_nick, user="~user", host="host"),
        target=new_nick,
        event=IrcEvent(IrcEvents.NICK, {"new_nick": new_nick}),
    )


@pytest.fixture()
def game_calls():
    with (
        patch(f"{IRC}.remove_user_from_game") as removed,
        patch(f"{IRC}.add_user_update_to_game") as added,
        patch(f"{IRC}.TradeUseCase") as trade,
        patch.object(IrcEventRouter, "_add_information_text"),
        patch.object(IrcEventRouter, "_update_ui_user_list"),
        patch.object(IrcEventRouter, "_remember_nick_for_reconnect"),
    ):
        yield removed, added, trade


def rename(mock_state, mock_config, mock_ui, old_nick, new_nick):
    IrcEventRouter(
        mock_state, mock_config, mock_ui, nick_event(old_nick, new_nick)
    )._user_nick_change()


def test_other_user_rename_keeps_data_and_drops_old_nick(
    mock_state, mock_config, mock_ui, chat_users, game_calls
):
    removed, added, trade = game_calls
    chat_users["Old_Nick"] = ChatUser(
        "Old_Nick",
        faction=FactionsEnum.Freedom,
        in_game=True,
        afk=True,
        irc_mode="@",
    )
    mock_state.last_private_message_from = "Old_Nick"

    rename(mock_state, mock_config, mock_ui, "Old_Nick", "New_Nick")

    assert "Old_Nick" not in chat_users
    renamed = chat_users["New_Nick"]
    assert renamed.name == "New_Nick"
    assert renamed.faction == FactionsEnum.Freedom
    assert renamed.in_game and renamed.afk and renamed.irc_mode == "@"
    assert mock_state.last_private_message_from == "New_Nick"
    removed.assert_called_once_with("Old_Nick")
    added.assert_called_once_with(renamed)
    trade.handle_user_renamed.assert_called_once_with("Old_Nick", "New_Nick")


def test_rename_keeps_a_picked_avatar(
    mock_state, mock_config, mock_ui, chat_users, game_calls
):
    picked = "crc_icon_actor_dolg_3"
    chat_users["Old_Nick"] = ChatUser(
        "Old_Nick", faction=FactionsEnum.Freedom, avatar=picked
    )

    rename(mock_state, mock_config, mock_ui, "Old_Nick", "New_Nick")

    assert chat_users["New_Nick"].avatar == picked


def test_rename_updates_an_automatic_avatar(
    mock_state, mock_config, mock_ui, chat_users, game_calls
):
    freedom = FactionsEnum.Freedom
    # their app sends the automatic avatar's id like any other
    chat_users["Old_Nick"] = ChatUser(
        "Old_Nick",
        faction=freedom,
        avatar=calculate_icon_based_on_faction_and_name(
            freedom.value, "Old_Nick"
        ),
    )

    rename(mock_state, mock_config, mock_ui, "Old_Nick", "New_Nick")

    assert chat_users[
        "New_Nick"
    ].avatar == calculate_icon_based_on_faction_and_name(
        freedom.value, "New_Nick"
    )


def test_rename_of_unknown_user_leaves_no_old_entry(
    mock_state, mock_config, mock_ui, chat_users, game_calls
):
    rename(mock_state, mock_config, mock_ui, "Ghost", "Ghost_2")

    IrcEventRouter._remember_nick_for_reconnect.assert_not_called()

    assert "Ghost" not in chat_users
    assert chat_users["Ghost_2"].name == "Ghost_2"
    assert all(user.name != "Ghost" for user in chat_users.values())


def test_server_confirms_our_rename_from_options(
    mock_state, mock_config, mock_ui, chat_users, game_calls
):
    """Options already moved us to the new nick before the server echo."""
    _removed, _added, trade = game_calls
    me = chat_users.pop("test nick")
    me.name = "brand_new"
    me.faction = FactionsEnum.Duty
    chat_users["brand_new"] = me
    mock_state.nick = "brand_new"

    rename(mock_state, mock_config, mock_ui, "test nick", "brand_new")

    assert list(chat_users) == ["brand_new"]
    assert chat_users["brand_new"].faction == FactionsEnum.Duty
    assert mock_state.nick == "brand_new"
    trade.handle_user_renamed.assert_not_called()
    IrcEventRouter._remember_nick_for_reconnect.assert_called_once_with(
        "brand_new"
    )


def test_our_rename_without_options(
    mock_state, mock_config, mock_ui, chat_users, game_calls
):
    rename(mock_state, mock_config, mock_ui, "test nick", "brand_new")

    assert list(chat_users) == ["brand_new"]
    assert mock_state.nick == "brand_new"


def test_reconnect_uses_confirmed_nick(mock_state, mock_config, mock_ui):
    """The IRC client must not register with an old nick on reconnect."""
    irc = Mock()
    irc.nick = "test nick"
    router = IrcEventRouter(
        mock_state, mock_config, mock_ui, nick_event("test nick", "brand_new")
    )
    router._remember_nick_for_reconnect("brand_new", irc=irc)

    assert irc.nick == "brand_new"


def welcome(registered_nick):
    return Message(None, None, "376", [registered_nick, "End of /MOTD"])


@pytest.mark.parametrize(
    "registered_nick, expected_nick_command",
    [
        ("old_nick", "NICK test_nick"),
        ("test_nick", None),
        ("test_nick_", None),
        ("test_nick__", None),
    ],
)
@pytest.mark.asyncio
async def test_welcome_asks_back_for_our_nick(
    mock_state, registered_nick, expected_nick_command
):
    mock_state.nick = "test_nick"
    mock_state.fake_disconnect = True
    outgoing_queue = OutgoingQueue()

    await handle_welcome_message(
        Mock(), welcome(registered_nick), Mock(), mock_state, outgoing_queue
    )

    sent = [
        str(outgoing_queue.get_nowait()) for _ in range(outgoing_queue.qsize())
    ]
    assert sent == ([expected_nick_command] if expected_nick_command else [])
