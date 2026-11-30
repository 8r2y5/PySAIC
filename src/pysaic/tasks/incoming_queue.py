import logging

from pysaic.handlers import handle_incoming_event
from pysaic.state import State

logger = logging.getLogger(__name__)


async def incoming_queue_processing(
    state: State, incoming_queue, ui, pysaic_config
):
    # Gateway/Router for incoming events

    logger.debug("Starting incoming queue processing")
    while True:
        # wakes up as soon as something arrives instead of polling
        event = await incoming_queue.get()
        try:
            if event is None:
                break
            try:
                handle_incoming_event(state, event, ui, pysaic_config)
            except Exception:
                logger.exception("Could not handle event %r", event)
                raise
        finally:
            incoming_queue.task_done()

    logger.debug("Stopping incoming queue processing")
