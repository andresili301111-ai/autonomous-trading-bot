# Market universe scanning and liquidity filters

`MarketUniverseScanner` discovers instruments exposed by one CCXT exchange instance. It can filter by:

- market kind: Spot, Swap or Futures;
- quote currency and active-market status;
- 24-hour quote-currency volume (`min_quote_volume`);
- ticker bid/ask spread (`max_spread_pct`);
- presence of ticker bid/ask values (`require_bid_ask`);
- visible order-book notional on both sides (`min_orderbook_depth_quote`).

## Order-book depth

Set `min_orderbook_depth_quote` to a positive `Decimal` to enable depth checks. The scanner then calls the venue's `fetch_order_book(symbol, limit)` for each candidate, bounded by the scanner concurrency setting. It sums `price * amount` across the returned bid levels and separately across ask levels. A market passes only when **both** sides meet the configured threshold.

The candidate exposes `bid_depth_quote` and `ask_depth_quote` when this filter is enabled. If the exchange does not implement `fetch_order_book`, the scan raises `NotImplementedError` rather than silently treating missing depth as liquid.

## Important limits

- Depth is a snapshot of the top N levels returned by the exchange, not a guarantee of executable liquidity or a fill.
- The quote-volume filter uses the ticker's `quoteVolume`, or estimates it from `baseVolume * last` when quote volume is absent.
- Spread is calculated from ticker bid/ask, not reconstructed from the order book.
- Venue-specific trading constraints are reported as market metadata (`min_amount`, `min_cost`, precision); this scanner does not submit orders or prove that every venue-specific constraint has been enforced.
- REST rate limits and venue availability still apply. Use an appropriately conservative concurrency value.

No credentials or order submission are used by this scanner.
