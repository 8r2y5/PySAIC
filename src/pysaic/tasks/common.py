import logging

import inject

from pysaic.entities import IncomingQueue, OutgoingQueue
from pysaic.state import State

logger = logging.getLogger(__name__)


@inject.autoparams()
def close_everything_callback(
    task,
    outgoing_queue: OutgoingQueue,
    incoming_queue: IncomingQueue,
    state: State,
):
    logger.info("Closing everything because of %r", task)
    state.shutting_down.set()
    incoming_queue.put_nowait(None)
    outgoing_queue.put_nowait(None)
    error = task.exception()

    try:
        task.result()
    except Exception as exception:
        logger.error(
            "error while getting task result: %s", exception, exc_info=True
        )

    if error:
        logger.warning("error in task: %s", error, exc_info=True)
    else:
        logger.info("task %s finished, there was no error", task.get_name())
