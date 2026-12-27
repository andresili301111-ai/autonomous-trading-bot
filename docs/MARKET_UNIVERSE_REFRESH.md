# Automatic market-universe refresh

MarketUniverseService periodically calls ExchangeRegistry.scan_all and
publishes an immutable, versioned snapshot only after the complete scan
succeeds.

## Guarantees

- The first scan begins immediately when the service starts.
- All registered exchange/market-type results are published atomically.
- An empty result (including an unconfigured registry) is not accepted as a
  successful universe snapshot.
- A failed refresh records its error and preserves the last known good snapshot.
- The service retries after the configured interval and supports clean shutdown.
- Consumers can check snapshot age before using it for strategy or risk decisions.

## Boundaries

This service does not guarantee that an exchange has exposed every market,
that market metadata is current between refreshes, or that a symbol is tradable
for a specific account. Per-venue pagination, market delisting, rate limits,
maintenance windows, and contract metadata still require adapter-specific
verification. A stale snapshot must be rejected by the downstream risk gate.
