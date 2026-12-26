"""
The trade code is tested on its own elsewhere; these check that IRC events,
connection changes and lines from the game actually reach it.
"""

from unittest.mock import Mock, patch

import pytest

from pysaic.entities import IncomingEvent, IncomingMessage, IrcEvent, IrcUser
from pysaic.enums import AppEventEnum, IrcEvents
from pysaic.router.app_event_router import AppEventRouter
from pysaic.router.incoming_router import IncomingRouter
from pysaic.router.irc_event_router import IrcEventRouter
from pysaic.script_reader import router as script_router

IRC = "pysaic.router.irc_event_router"
APP = "pysaic.router.app_event_router"


# --- IRC events -------------------------------------------------------------


@pytest.fixture
def irc_route(mock_state, mock_config, mock_ui):
    def _route(event_type, author, payload=None):
        event = IncomingEvent(
            author=IrcUser(author, "u", "host"),
            target="#chan",
            event=IrcEvent(type=event_type, payload=payload),
        )
        with (
            patch(f"{IRC}.TradeUseCase") as trade,
            patch(f"{IRC}.remove_user_from_game"),
            patch(f"{IRC}.add_user_update_to_game"),
            patch(f"{IRC}.handle_synced_hazards"),
            patch.object(IrcEventRouter, "_update_ui_user_list"),
            patch.object(IrcEventRouter, "_add_information_text"),
            patch.object(IrcEventRouter, "_add_information_event"),
        ):
            IrcEventRouter(mock_state, mock_config, mock_ui, event).route()
        return trade

    return _route


@pytest.mark.parametrize(
    "event_type,payload",
    [
        (IrcEvents.PART, None),
        (IrcEvents.PART, {"reason": "left", "destroy_reason": None}),
        (IrcEvents.QUIT, None),
    ],
)
def test_partner_leaving_reaches_trade(irc_route, event_type, payload):
    trade = irc_route(event_type, "Partner", payload)
    trade.handle_user_left.assert_called_once_with("Partner")


def test_our_own_part_does_not_cancel_by_nick(irc_route):
    trade = irc_route(IrcEvents.QUIT, "test nick")
    trade.handle_user_left.assert_not_called()


def test_kicked_partner_reaches_trade(irc_route):
    trade = irc_route(
        IrcEvents.KICK,
        "Op",
        {"kicked_nick": "Partner", "reason": "spam"},
    )
    trade.handle_user_left.assert_called_once_with("Partner")


def test_kick_of_user_not_in_list_still_reaches_trade(irc_route):
    # the kicked user was never in chat_users: must not raise before the
    # trade is told
    trade = irc_route(
        IrcEvents.KICK,
        "Op",
        {"kicked_nick": "Ghost", "reason": "spam"},
    )
    trade.handle_user_left.assert_called_once_with("Ghost")


def test_being_kicked_ourselves_does_not_call_user_left(irc_route):
    trade = irc_route(
        IrcEvents.KICK,
        "Op",
        {"kicked_nick": "test nick", "reason": "spam"},
    )
    trade.handle_user_left.assert_not_called()


def test_partner_rename_reaches_trade(irc_route):
    trade = irc_route(IrcEvents.NICK, "Partner", {"new_nick": "Partner2"})
    trade.handle_user_renamed.assert_called_once_with("Partner", "Partner2")


# --- connection / game socket events ---------------------------------------


@pytest.fixture
def app_router(mock_state, mock_config, mock_ui):
    def _make(what, payload=None):
        event = IncomingEvent.create_app_event(what=what, payload=payload)
        return AppEventRouter(mock_state, mock_config, mock_ui, event)

    return _make


def test_lost_server_connection_reaches_trade(app_router):
    router = app_router(AppEventEnum.CONNECTION_TO_SERVER_ISSUE, "reset")
    with (
        patch(f"{APP}.TradeUseCase") as trade,
        patch.object(AppEventRouter, "_add_information_text"),
        patch.object(AppEventRouter, "_update_ui_user_list"),
        patch.object(AppEventRouter, "_update_crc_users_data"),
    ):
        router._handle_connection_to_server_issue()
    trade.handle_lost_server_connection.assert_called_once_with()


def test_game_reconnect_delivers_pending_items(app_router, mock_state):
    transport = Mock()
    router = app_router(AppEventEnum.GAME_TRANSPORT_CREATED, transport)
    with (
        patch(f"{APP}.TradeUseCase") as trade,
        patch.object(
            AppEventRouter, "_handle_user_state_according_to_game_process"
        ),
    ):
        router._handle_game_transport_created()
    assert mock_state.game_transport is transport
    trade.deliver_pending_items.assert_called_once_with()


def test_game_closing_aborts_trade(app_router, mock_state):
    mock_state.is_in_channel.is_set.return_value = True
    router = app_router(AppEventEnum.IN_GAME, False)
    with patch(f"{APP}.TradeUseCase") as trade, patch(f"{APP}.stop_afk_tasks"):
        router._handle_game_is_not_running()
    trade.abort_trade.assert_called_once_with(reason="connection_lost")


def test_old_game_socket_closing_keeps_the_new_one(app_router, mock_state):
    current, old = Mock(), Mock()
    mock_state.game_transport = current
    router = app_router(AppEventEnum.GAME_TRANSPORT_DELETED, old)
    with patch.object(
        AppEventRouter, "_handle_user_state_according_to_game_process"
    ) as update:
        router._handle_game_transport_deleted()
    assert mock_state.game_transport is current
    update.assert_not_called()


def test_current_game_socket_closing_clears_it(app_router, mock_state):
    current = Mock()
    mock_state.game_transport = current
    router = app_router(AppEventEnum.GAME_TRANSPORT_DELETED, current)
    with patch.object(
        AppEventRouter, "_handle_user_state_according_to_game_process"
    ) as update:
        router._handle_game_transport_deleted()
    assert mock_state.game_transport is None
    update.assert_called_once()


# --- trade messages from the partner ---------------------------------------


def test_trade_ctcp_reaches_trade(mock_state, mock_config, mock_ui):
    mock_config.blocked_users = {}
    mock_config.blocked_words = []
    message = IncomingMessage(
        author=IrcUser("Partner", "u", "host"),
        target="test nick",
        content="\x01SAICTRADE.ADD 2/AB12/1/beer/1/1.00\x01",
    )
    with patch("pysaic.router.incoming_router.TradeUseCase") as trade:
        IncomingRouter(mock_state, mock_config, mock_ui, event=message)()
    trade.handle_incoming_ctcp.assert_called_once_with(
        "Partner", "SAICTRADE.ADD 2/AB12/1/beer/1/1.00"
    )


@pytest.mark.parametrize("ctcp", ["SAICTRADE.INIT", "SAICBOUNTY.ASK"])
def test_a_private_ctcp_sent_to_the_whole_channel_is_ignored(
    mock_state, mock_config, mock_ui, ctcp
):
    mock_config.blocked_users = {}
    mock_config.blocked_words = []
    message = IncomingMessage(
        author=IrcUser("Mallory", "m", "evil.host"),
        target="#chan",
        content=f"\x01{ctcp} 2/AB12\x01",
    )
    with (
        patch("pysaic.router.incoming_router.TradeUseCase") as trade,
        patch("pysaic.use_cases.bounty_protocol.handle_incoming_ctcp") as ask,
    ):
        IncomingRouter(mock_state, mock_config, mock_ui, event=message)()
        assert not trade.handle_incoming_ctcp.called and not ask.called
        message.target = "test nick"
        IncomingRouter(mock_state, mock_config, mock_ui, event=message)()
        assert trade.handle_incoming_ctcp.called or ask.called


# --- lines from the game ----------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "line,method,payload",
    [
        (
            "TradeAddItem/AB12/1/beer/1/single/1.00",
            "handle_game_add_item",
            "AB12/1/beer/1/single/1.00",
        ),
        ("TradeDelItem/AB12/1", "handle_game_del_item", "AB12/1"),
        ("TradeSetAmount/AB12/1/5", "handle_game_set_amount", "AB12/1/5"),
        ("TradeCheckResult/AB12/1/1", "handle_game_check_result", "AB12/1/1"),
        ("TradeAccept/AB12", "handle_game_accept", "AB12"),
        ("TradeVerifyResult/AB12/1", "handle_game_verify_result", "AB12/1"),
        (
            "TradeCancel/AB12/window_closed",
            "handle_game_cancel",
            "AB12/window_closed",
        ),
    ],
)
async def test_game_trade_lines_reach_trade(mock_state, line, method, payload):
    mock_state.got_first_handshake.is_set.return_value = True
    with patch("pysaic.use_cases.trade.TradeUseCase") as trade:
        await script_router.router.dispatch(line)
    getattr(trade, method).assert_called_once_with(payload)


@pytest.mark.asyncio
async def test_game_lines_wait_for_handshake(mock_state):
    mock_state.got_first_handshake.is_set.return_value = False
    with (
        patch("pysaic.use_cases.trade.TradeUseCase") as trade,
        patch.object(script_router, "ask_for_handshake") as ask,
    ):
        await script_router.router.dispatch("TradeAccept/AB12")
    trade.handle_game_accept.assert_not_called()
    ask.assert_called_once()


@pytest.mark.asyncio
async def test_unknown_or_broken_game_line_is_ignored(mock_state):
    mock_state.got_first_handshake.is_set.return_value = True
    # neither may raise
    await script_router.router.dispatch("NoSuchType/x")
    await script_router.router.dispatch("no separator at all")
