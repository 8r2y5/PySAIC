import logging
import re

import inject

from pysaic.config import Config
from pysaic.controllers.game import add_money_to_user, remove_money_from_player
from pysaic.entities import (
    IncomingEvent,
    IncomingQueue,
    OutgoingMessage,
    OutgoingQueue,
)
from pysaic.enums import FactionsEnum, HistoryMessageEnum
from pysaic.history.types import MessageType
from pysaic.settings import END_OF_ACTOR_CHARACTER
from pysaic.state import State
from pysaic.ui.history.renderer import ChatLine
from pysaic.use_cases.ui.use_case import UiUseCase

incoming_money_transfer_regexp = re.compile(
    rf"actor_\w+ pay {END_OF_ACTOR_CHARACTER}[ ]?(\d+)"
)

logger = logging.getLogger(__name__)

# players whose money waits for my game at once: a flood of made-up nicks
# can't fill the memory
MAX_PENDING_SENDERS = 100


def give_pending_money(state: State) -> None:
    """Money that came while the game was AFK or loading."""
    for nick, amount in list(state.pending_money.items()):
        taken = add_money_to_user(
            nick,
            str(state.player.reputation),
            str(state.player.rank),
            str(amount),
        )
        if taken is False:
            return
        del state.pending_money[nick]


class IncomingMoneyTransferUseCase(UiUseCase):
    def execute(self):
        if not self.state.is_game_running:
            logger.warning("Game is not running")
            return

        if self.config.block_money_transfer:
            logger.warning("Money transfer is blocked")
            return

        if not self.event.content.startswith("actor_"):
            logger.warning(
                "Content does not start with 'actor_': %r",
                self.event.content,
            )
            return

        match = incoming_money_transfer_regexp.match(self.event.content)
        if not match:
            logger.warning(
                "Content does not match the regexp: %r",
                self.event.content,
            )
            return

        amount = match.group(1)

        self._add_message_to_ui(amount)

        user = self.chat_users.get(
            self.event.author.nick, self.chat_users[self.state.nick]
        )

        history_user = user.copy()
        history_user.name = self.event.author.nick
        self.state.add_message(
            HistoryMessageEnum.money_recv, history_user, str(amount)
        )

        taken = add_money_to_user(
            self.event.author.nick, user.reputation, user.rank, amount
        )
        if taken is False:
            self._keep_for_later(self.event.author.nick, int(amount))

    def _keep_for_later(self, nick: str, amount: int):
        """The game is AFK or loading: it gets the money on the next sync."""
        pending = self.state.pending_money
        if nick not in pending and len(pending) >= MAX_PENDING_SENDERS:
            logger.warning("Too much money waiting, %s's is dropped", nick)
            return
        pending[nick] = pending.get(nick, 0) + amount

    def _add_message_to_ui(self, amount):
        text = f"have send you {amount} RUB."
        self._render(
            ChatLine(
                created_at=self.event.created_at,
                content=text,
                author=self.event.author.nick,
                author_tags=self._get_faction_color(self.event.author.nick),
                content_tags=["Information"],
            )
        )
        self.ui.scroll_chat_to_end()
        self.history.record(
            channel=self.config.server.previous_channel,
            msg_type=MessageType.system,
            content=text,
            author=self.event.author,
            faction=self._author_faction(self.event.author.nick),
            created_at=self.event.created_at,
        )


@inject.autoparams()
def send_money_use_case(
    target,
    amount,
    outgoing_queue: OutgoingQueue,
    config: Config,
    state: State,
    incoming_queue: IncomingQueue,
) -> bool:
    if not state.is_game_running:
        logger.debug("Game is not running in order to send money.")
        incoming_queue.put_nowait(
            IncomingEvent.create_information_event(
                "You need to be in game to send money."
            )
        )
        return False

    if config.block_money_transfer:
        logger.debug("Money transfer is blocked.")
        incoming_queue.put_nowait(
            IncomingEvent.create_information_event(
                "Money transfer is blocked. Change it in the settings."
            )
        )
        return False

    if target.startswith("@"):
        target = target[1:]

    target_user = state.chat_users.get(target)
    if not target_user:
        incoming_queue.put_nowait(
            IncomingEvent.create_information_event(
                f"{target!r} is not in the chat."
            )
        )
        return False

    if target_user.in_game is False:
        incoming_queue.put_nowait(
            IncomingEvent.create_information_event(
                f"{target!r} is not in game."
            )
        )
        return False

    if not state.money_enough(amount):
        logger.debug("Not enough money to send.")
        incoming_queue.put_nowait(
            IncomingEvent.create_information_event(
                "You don't have enough money to send."
            )
        )
        return False

    # first take it: nothing is sent while the game is AFK or loading
    if remove_money_from_player(state.player, target, amount) is False:
        incoming_queue.put_nowait(
            IncomingEvent.create_information_event(
                "Your game can't pay right now (AFK or loading), "
                "nothing was sent."
            )
        )
        return False

    logger.debug("Sending money %r to %r", amount, target)
    outgoing_queue.put_nowait(
        OutgoingMessage(
            target=target,
            content=(
                f"{FactionsEnum(config.current_faction).value} pay "
                f"{END_OF_ACTOR_CHARACTER} "
                f"{amount}"
            ),
        )
    )
    user = state.chat_users.get(target) or state.player.create_chat_user()
    user.name = target
    state.add_message(HistoryMessageEnum.money_sent, user, str(amount))
    return True
