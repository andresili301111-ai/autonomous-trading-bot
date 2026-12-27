import asyncio

import pytest

from autotrader.async_ccxt import AsyncCCXTMarketDataProvider


@pytest.mark.asyncio
async def test_sandbox_setup_failure_closes_created_async_exchange():
    class FakeExchange:
        closed = False

        def set_sandbox_mode(self, enabled):
            raise RuntimeError("sandbox initialization failed")

        async def close(self):
            self.closed = True

    exchange = FakeExchange()
    with pytest.raises(RuntimeError, match="sandbox initialization failed"):
        AsyncCCXTMarketDataProvider("fake", sandbox=True, exchange=exchange)

    await asyncio.sleep(0)
    assert exchange.closed is True


@pytest.mark.asyncio
async def test_missing_sandbox_switch_closes_created_async_exchange():
    class FakeExchange:
        closed = False

        async def close(self):
            self.closed = True

    exchange = FakeExchange()
    with pytest.raises(NotImplementedError, match="sandbox switch"):
        AsyncCCXTMarketDataProvider("fake", sandbox=True, exchange=exchange)

    await asyncio.sleep(0)
    assert exchange.closed is True
