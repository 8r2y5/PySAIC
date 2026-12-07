import asyncio
import logging

logger = logging.getLogger(__name__)

# asyncio keeps only weak references to tasks, so a task nobody holds can be
# garbage collected before it finishes; these are held until they end
_running_tasks: set[asyncio.Task] = set()


def keep_task_reference(task: asyncio.Task) -> asyncio.Task:
    """
    Holds a fire-and-forget task until it ends and logs its error, which
    would otherwise only show up as "exception was never retrieved".
    """
    _running_tasks.add(task)
    task.add_done_callback(_forget_task)
    return task


def _forget_task(task: asyncio.Task) -> None:
    _running_tasks.discard(task)
    if task.cancelled():
        return
    error = task.exception()
    if error is not None:
        logger.error(
            "Background task %s failed",
            task.get_name(),
            exc_info=error,
        )
