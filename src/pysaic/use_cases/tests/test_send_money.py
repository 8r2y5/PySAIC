"""/pay: the money leaves my game before anything is sent."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from pysaic.entities import ChatUser
from pysaic.settings import END_OF_ACTOR_CHARACTER
from pysaic.state import State
from pysaic.use_cases import money_transfer


@pytest.mark.parametrize("taken", [True, False])
def test_money_sent_to_me_is_kept_when_my_game_cannot_take_it(taken):
    state = State(Mock(nick="Wolf", current_avatar="1"))
    state.is_game_running = True
    transfer = Mock(
        state=state,
        config=SimpleNamespace(block_money_transfer=False),
        chat_users={"Fox": ChatUser("Fox"), "Wolf": ChatUser("Wolf")},
    )
    transfer.event.author.nick = "Fox"
    transfer.event.content = f"actor_stalker pay {END_OF_ACTOR_CHARACTER} 500"
    with patch.object(money_transfer, "add_money_to_user", return_value=taken):
        money_transfer.IncomingMoneyTransferUseCase.execute(transfer)
    if taken:
        transfer._keep_for_later.assert_not_called()
    else:
        transfer._keep_for_later.assert_called_once_with("Fox", 500)


@pytest.mark.parametrize("taken", [True, False])
def test_nothing_is_sent_when_my_game_cannot_pay(taken):
    config = Mock(nick="Wolf", current_avatar="1")
    state = State(config)
    state.is_game_running = True
    state.player.money = 1000
    state.chat_users["Fox"] = ChatUser("Fox", in_game=True)
    outgoing, incoming = Mock(), Mock()
    with patch.object(
        money_transfer, "remove_money_from_player", return_value=taken
    ):
        sent = money_transfer.send_money_use_case(
            "Fox",
            500,
            outgoing_queue=outgoing,
            config=SimpleNamespace(
                block_money_transfer=False, current_faction="actor_stalker"
            ),
            state=state,
            incoming_queue=incoming,
        )
    assert sent is taken
    assert outgoing.put_nowait.called is taken
    assert incoming.put_nowait.called is not taken
