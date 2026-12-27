# Resilient market-data streams

`ReconnectingStream` wraps an async iterator supplied by a venue adapter and
reconnects after transport failures or unexpected stream completion. It uses
exponential backoff with a configurable cap, a bounded retry count by default,
natural consumer backpressure, and immediate cancellation propagation.

Example with an adapter that exposes CCXT Pro `watch_ohlcv`:

```python
from autotrader.async_ccxt import AsyncCCXTMarketDataProvider
from autotrader.market_stream import ReconnectingStream

provider = AsyncCCXTMarketDataProvider("binance", market_type="spot")
stream = ReconnectingStream(
    lambda: provider.watch_ohlcv("BTC/USDT", "1m"),
    initial_backoff=0.5,
    max_backoff=15,
    max_retries=8,
)

async for bars in stream:
    process_market_bars(bars)
```

Always close the exchange provider in the owning task/finally block. The
wrapper does not create a WebSocket client or add venue protocol support.
Standard CCXT REST support does not imply WebSocket support: the configured
exchange object must expose the relevant `watch_*` method (typically through
CCXT Pro) or a venue-specific adapter must supply the async iterator.

Retries are bounded by default. `max_retries=None` explicitly opts into
unlimited retries and should only be used when the application has an
independent health monitor and shutdown mechanism. Repeated disconnects count
toward the retry limit even if a short-lived connection emitted data.

This component handles stream lifecycle only. It does not guarantee sequence
continuity, order-book snapshot/delta synchronization, deduplication, durable
event delivery, private account reconciliation, or exchange order execution.
Those remain separate responsibilities and require venue contract tests.
