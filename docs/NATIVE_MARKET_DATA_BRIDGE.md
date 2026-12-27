# Native CCXT market-data bridge

`NativeMarketDataBridge` connects the existing async CCXT OHLCV stream to the C++17 `StreamProcessor` and emits the engine's canonical `EventEnvelope` objects.

## Data path

1. `AsyncCCXTMarketDataProvider.watch_ohlcv(symbol, timeframe)` supplies normalized Python `Bar` batches.
2. Python preserves `Decimal` values and serializes them as decimal strings at the binding boundary.
3. C++ validates decimal-string syntax and queues `BarEvent` records without converting prices or volume to binary floating point.
4. The bridge drains the native queue and emits `EventType.MARKET_DATA` envelopes, ready for the existing Python `EventBus` or a `MarketDataPort` consumer.

## Safety and limitations

- If the native extension is unavailable, the bridge uses the Python fallback and preserves the same event shape.
- Native queue overflow raises `NativeStreamOverflow` and fails the stream closed. A partially accepted batch is discarded rather than exposed as a complete snapshot.
- The C++ queue is in-memory and bounded; it is not a durable broker or event store.
- Python's validated `Bar` remains the authority for OHLC numerical/range semantics. C++ validates decimal text and event metadata without lossy float conversion.
- The bridge does not place orders, bypass risk checks, or connect private exchange endpoints.
- The CCXT WebSocket method is available only when the installed exchange client exposes `watch_ohlcv` (typically CCXT Pro or a venue-specific adapter).

## Example

```python
from autotrader.async_ccxt import AsyncCCXTMarketDataProvider
from autotrader.market_stream import ReconnectingStream
from autotrader.native.market_data import NativeMarketDataBridge

provider = AsyncCCXTMarketDataProvider("bybit", market_type="spot")
source = ReconnectingStream(lambda: provider.watch_ohlcv("BTC/USDT", "1m"))
bridge = NativeMarketDataBridge("bybit")

try:
    async for event in bridge.stream(source):
        await event_bus.publish(event)
finally:
    await provider.close()
```
