import asyncio
import gc
import logging

import pytest

from pysaic.tasks import background
from pysaic.tasks.background import keep_task_reference


async def _finish(result):
    await asyncio.sleep(0)
    return result


async def _fail():
    await asyncio.sleep(0)
    raise ValueError("boom")


@pytest.mark.asyncio
async def test_task_is_held_until_it_ends():
    task = keep_task_reference(
        asyncio.get_running_loop().create_task(_finish(7))
    )
    assert task in background._running_tasks

    gc.collect()
    assert await task == 7
    await asyncio.sleep(0)

    assert task not in background._running_tasks


@pytest.mark.asyncio
async def test_failed_task_is_logged(caplog):
    caplog.set_level(logging.ERROR, logger=background.__name__)
    task = keep_task_reference(
        asyncio.get_running_loop().create_task(_fail(), name="FailingTask")
    )
    with pytest.raises(ValueError):
        await task
    await asyncio.sleep(0)

    assert "Background task FailingTask failed" in caplog.text
    assert task not in background._running_tasks


@pytest.mark.asyncio
async def test_cancelled_task_is_not_logged(caplog):
    caplog.set_level(logging.ERROR, logger=background.__name__)
    task = keep_task_reference(
        asyncio.get_running_loop().create_task(asyncio.sleep(10))
    )
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0)

    assert caplog.text == ""
    assert task not in background._running_tasks
