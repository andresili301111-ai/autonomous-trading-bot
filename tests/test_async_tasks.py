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
