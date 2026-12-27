import asyncio

import pytest

from autotrader.engine.async_tasks import AsyncTaskQueue


@pytest.mark.asyncio
async def test_queue_executes_and_returns_result():
    async with AsyncTaskQueue(workers=2, maxsize=2) as queue:
        assert await queue.submit(lambda: asyncio.sleep(0, result=42)) == 42


@pytest.mark.asyncio
async def test_queue_propagates_worker_error():
    async with AsyncTaskQueue() as queue:
        async def fail():
            raise ValueError("boom")
        with pytest.raises(ValueError, match="boom"):
            await queue.submit(fail)


@pytest.mark.asyncio
async def test_queue_rejects_work_after_close():
    queue = AsyncTaskQueue()
    await queue.start()
    await queue.close()
    with pytest.raises(RuntimeError):
        await queue.submit(lambda: asyncio.sleep(0))


@pytest.mark.asyncio
async def test_queue_close_finishes_after_caller_cancellation():
    queue = AsyncTaskQueue(workers=1, maxsize=1)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def operation():
        entered.set()
        await release.wait()
        return "finished"

    await queue.start()
    submission = asyncio.create_task(queue.submit(operation))
    await entered.wait()

    closing = asyncio.create_task(queue.close())
    await asyncio.sleep(0)
    closing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closing

    assert queue._closing is True
    assert queue._started is True
    release.set()
    assert await submission == "finished"
    await queue.close()
    assert queue._started is False
    assert queue._tasks == []
