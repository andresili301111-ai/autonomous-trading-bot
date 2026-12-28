import pytest

from scripts import refresh_market_universe as job


class TemporaryExchangeError(Exception):
    pass


@pytest.mark.asyncio
async def test_retry_async_uses_bounded_exponential_backoff(monkeypatch):
    calls = 0
    delays = []

    async def operation():
        nonlocal calls
        calls += 1
        if calls < 3:
            raise TemporaryExchangeError("temporary")
        return "ok"

    async def fake_sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(job.asyncio, "sleep", fake_sleep)
    result = await job._retry_async(
        operation,
        retryable_errors=(TemporaryExchangeError,),
        attempts=3,
        base_delay_seconds=2,
    )

    assert result == "ok"
    assert calls == 3
    assert delays == [2, 4]


@pytest.mark.asyncio
async def test_retry_async_does_not_retry_non_retryable_errors():
    calls = 0

    async def operation():
        nonlocal calls
        calls += 1
        raise ValueError("bad configuration")

    with pytest.raises(ValueError, match="bad configuration"):
        await job._retry_async(
            operation,
            retryable_errors=(TemporaryExchangeError,),
            attempts=3,
        )
    assert calls == 1


@pytest.mark.asyncio
async def test_main_verifies_b2_read_after_write(monkeypatch):
    class FakeStore:
        def __init__(self):
            self.body = None
            self.key = None

        def put_bytes(self, key, body, *, content_type):
            self.key = key
            self.body = body
            assert content_type == "application/json"

        def get_bytes(self, key):
            assert key == self.key
            return self.body

    store = FakeStore()

    async def fake_collect_groups():
        return {
            "okx:spot": {
                "status": "complete",
                "market_count": 1,
                "candidate_count": 1,
                "candidates": [{"symbol": "BTC/USDT"}],
            },
            "kraken:spot": {
                "status": "complete",
                "market_count": 1,
                "candidate_count": 1,
                "candidates": [{"symbol": "ETH/USD"}],
            },
        }

    monkeypatch.setattr(job, "collect_groups", fake_collect_groups)
    monkeypatch.setattr(job.B2ObjectStore, "from_env", classmethod(lambda cls: store))
    await job.main()

    assert store.key == job.OBJECT_KEY
    assert store.body is not None
