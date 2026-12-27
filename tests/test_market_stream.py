import asyncio

import pytest

from autotrader.market_stream import ReconnectingStream, StreamRetriesExhausted


@pytest.mark.asyncio
async def test_reconnects_after_transient_connection_error_and_yields_data():
    calls = 0

    def source_factory():
        nonlocal calls
        calls += 1
        if calls == 1:
            async def failed_source():
                raise ConnectionError("temporary disconnect")
                yield None
            return failed_source()

        async def working_source():
            yield "BTC/USDT"

        return working_source()

    stream = ReconnectingStream(source_factory, initial_backoff=0, max_retries=1)
    iterator = stream.__aiter__()
    assert await anext(iterator) == "BTC/USDT"
    # A healthy item resets the failure streak, so a later disconnect gets
    # a fresh retry allowance instead of exhausting the lifetime budget.
    assert await anext(iterator) == "BTC/USDT"
    assert calls == 3
    await iterator.aclose()


@pytest.mark.asyncio
async def test_zero_retries_fails_on_first_disconnect():
    async def failed_source():
        raise OSError("offline")
        yield None

    stream = ReconnectingStream(lambda: failed_source(), initial_backoff=0, max_retries=0)
    with pytest.raises(StreamRetriesExhausted) as error:
        await anext(stream.__aiter__())
    assert error.value.attempts == 1


@pytest.mark.asyncio
async def test_cancellation_is_not_retried_and_closes_source():
    started = asyncio.Event()
    closed = asyncio.Event()

    async def source():
        try:
            started.set()
            await asyncio.Event().wait()
            yield "never"
        finally:
            closed.set()

    iterator = ReconnectingStream(lambda: source(), initial_backoff=0).__aiter__()
    task = asyncio.create_task(anext(iterator))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set()


@pytest.mark.asyncio
async def test_closing_consumer_iterator_closes_active_source():
    closed = asyncio.Event()

    async def source():
        try:
            yield "BTC/USDT"
            await asyncio.Event().wait()
        finally:
            closed.set()

    iterator = ReconnectingStream(lambda: source(), initial_backoff=0).__aiter__()
    assert await anext(iterator) == "BTC/USDT"
    await iterator.aclose()
    assert closed.is_set()


def test_rejects_invalid_retry_and_backoff_configuration():
    async def source():
        yield 1

    with pytest.raises(ValueError):
        ReconnectingStream(lambda: source(), max_retries=-1)
    with pytest.raises(ValueError):
        ReconnectingStream(lambda: source(), initial_backoff=2, max_backoff=1)
    with pytest.raises(ValueError):
        ReconnectingStream(lambda: source(), max_retries=True)


@pytest.mark.asyncio
async def test_successful_market_data_resets_consecutive_reconnect_failures():
    calls = 0

    def source_factory():
        nonlocal calls
        calls += 1
        current = calls

        async def source():
            if current == 1:
                yield "tick-1"
                raise ConnectionError("disconnect after first tick")
            if current == 2:
                yield "tick-2"
                raise ConnectionError("disconnect after second tick")
            yield "tick-3"

        return source()

    iterator = ReconnectingStream(
        source_factory,
        initial_backoff=0,
        max_retries=1,
    ).__aiter__()

    assert await anext(iterator) == "tick-1"
    assert await anext(iterator) == "tick-2"
    assert await anext(iterator) == "tick-3"
    assert calls == 3
    await iterator.aclose()
