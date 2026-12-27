# UTC multi-timeframe OHLCV aggregation

The autotrader.timeframes.aggregate_ohlcv utility derives larger fixed-length
candles from a strictly ordered sequence of normalized Bar values.

## Safety and semantics

- Supports fixed UTC intervals expressed in seconds, minutes, hours or days
  (for example 30s, 5m, 1h, 1d). Calendar months and weeks are intentionally
  not guessed.
- Requires one instrument, unique increasing timestamps and timestamps aligned
  to the source interval. Timestamps represent source-candle opening times, as
  returned by CCXT OHLCV.
- Target intervals must be integer multiples of the source interval.
- Emits only complete target buckets that have also closed by the supplied
  as_of timestamp (UTC now by default). A full count of source bars is not
  enough to treat the latest bucket as closed.
- A missing source candle drops that target bucket rather than silently
  fabricating data.
- include_partial=True is an explicit opt-in for diagnostics or provisional
  display; it may include incomplete or still-forming buckets. Strategies
  should normally consume only closed, complete candles.
- Aggregation uses first open, maximum high, minimum low, last close and summed
  volume. It does not adjust for venue-specific contract multipliers or quote
  currency conversion.

This utility complements exchange-native timeframe fetching; it does not
replace venue-specific OHLCV validation, websocket candle-finality checks,
historical gap repair, or multi-timeframe strategy synchronization.
