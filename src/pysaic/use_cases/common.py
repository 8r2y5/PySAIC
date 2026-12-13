import logging

import inject

from pysaic.config import Config
from pysaic.entities import OutgoingJoin, OutgoingQueue

logger = logging.getLogger(__name__)


def previous_channel_password(config: Config) -> str:
    """The password (key) of the channel we join on start, if it has one."""
    for channel_obj in config.server.channels:
        if channel_obj.name == config.server.previous_channel:
            return channel_obj.password
    return ""


@inject.autoparams()
def join_previous_channel(outgoing_queue: OutgoingQueue, config: Config):
    logger.info("Joining previous channel %r", config.server.previous_channel)

    outgoing_queue.put_nowait(
        OutgoingJoin(
            channel=config.server.previous_channel,
            password=previous_channel_password(config),
        )
    )
