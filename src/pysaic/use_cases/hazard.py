import asyncio
import logging
from datetime import datetime
from random import randint
from typing import cast

import inject

from pysaic.config import Config
from pysaic.controllers.game import trigger_hazard_in_game
from pysaic.entities import ChatUser, IncomingQueue
from pysaic.enums import NetworkDestroyReasonEnum
from pysaic.state import State
from pysaic.tasks.background import keep_task_reference

logger = logging.getLogger(__name__)


# reason -> (name shown in chat, Hazard/<type> command for the game)
SYNCED_HAZARDS: dict[NetworkDestroyReasonEnum, tuple[str, str]] = {
    NetworkDestroyReasonEnum.surge: ("Blowout", "Surge"),
    NetworkDestroyReasonEnum.psy_storm: ("Psy Storm", "Psy_Storm"),
}


@inject.autoparams()
def handle_synced_hazards(
    reason: NetworkDestroyReasonEnum,
    nick: str,
    loop: asyncio.AbstractEventLoop,
    config: Config,
    state: State,
    incoming_queue: IncomingQueue,
):
    if not config.sync_hazards:
        logger.debug("Synced hazards are disabled")
        return

    if state.got_first_handshake.is_set() is False:
        logger.debug("First handshake not received, skipping")
        return

    if state.is_under_network_destruction:
        logger.debug("Currently under network destruction, skipping")
        return

    if user := state.chat_users.get(nick):
        user = cast(ChatUser, user)
        if not user.in_game:
            logger.debug("User %s is not in game, skipping", nick)
            return

        if user.afk:
            logger.debug("User %s is AFK", nick)
            return

    if not state.player.in_game:
        logger.debug("We are not in game, skipping")
        return

    if state.player.afk:
        logger.debug("We are AFK, skipping")
        return

    if reason not in SYNCED_HAZARDS:
        logger.debug("Not a synced hazard: %r", reason)
        return
    hazard_name, hazard_type = SYNCED_HAZARDS[reason]

    now = datetime.now()
    cooldown_seconds = config.sync_hazards_cooldown * 60
    if (
        state.last_synced_hazard is not None
        and (now - state.last_synced_hazard).total_seconds() < cooldown_seconds
    ):
        logger.info(
            "Ignoring %s from %s due to cooldown (%.1fs remaining)",
            hazard_name,
            nick,
            cooldown_seconds
            - (now - state.last_synced_hazard).total_seconds(),
        )
        return

    logger.debug("Processing synced hazard: %s from %s", hazard_name, nick)
    state.last_synced_hazard = now

    # randomness here is on purpose
    warning_msg = (
        f"{hazard_name} is coming from {nick}, "
        f"it will arrive in approximately {randint(6, 14)} sec"
    )
    incoming_queue.create_information_event(warning_msg)

    async def _task():
        sleep_time = randint(6, 14)
        logger.debug("Triggering %s in %s", hazard_type, sleep_time)
        await asyncio.sleep(sleep_time)
        trigger_hazard_in_game(hazard_type)

    keep_task_reference(
        loop.create_task(_task(), name="trigger_hazard_in_game")
    )
