# Cloud market-universe refresh

## Purpose

Exchange market discovery and broad ticker screening run on GitHub-hosted
runners instead of the Intel Mac. The workflow refreshes a compact, versioned
snapshot every 30 minutes and stores it at
`market-universe/latest.json` in the private Backblaze B2 bucket.

The workflow uses public market-data endpoints only. It has no exchange API
keys, does not submit orders, and cannot change trading state.

## Exchange coverage

The initial adapter matrix covers Bybit, Binance USD-M, OKX, Kraken Spot, and
Kraken Futures. Spot and derivative market families are queried separately
where CCXT requires a market-specific default type.

A venue group that fails is marked `unavailable`; its error code is recorded
without exposing request details. The workflow retries transient rate-limit
and transport errors with bounded exponential backoff. The scan publishes a
snapshot only if at least two distinct venues complete successfully. The Mac
must consume only groups whose status is `complete`; it must not treat an
unavailable group as an empty market list. This is important because some
hosted runner networks may be blocked by an exchange's public API. If fewer
than two venues succeed, the workflow fails and B2 retains the previous
successful snapshot.

The existing `MarketUniverseScanner` supplies common metadata, 24-hour
volume, bid/ask, spread, and venue precision fields. No order-book depth
requests are made, because scanning depth for every pair would create
unnecessary API load and rate-limit pressure.

After each upload, the job reads the object back from B2 and compares the
bytes and snapshot freshness before reporting success.

## Mac consumption

On the Mac, configure the existing ignored `.env` with the already provisioned
B2 endpoint, bucket, and application-key values. Run:

```sh
python scripts/download_market_universe.py
```

The downloader validates the schema and freshness (one hour by default) and
atomically writes `.local/market-universe/latest.json`. A stale or malformed
snapshot is rejected. The trading engine must continue to apply its own
current-price checks and independent Risk Manager checks; this snapshot is
only a candidate-universe cache, never an order instruction.

This cloud producer and safe Mac downloader do not wire the snapshot into
strategy execution: the current Mac runtime has no active strategy supervisor
or autonomous order-placement path. That integration must be done together
with the verified strategy runtime, not by bypassing risk.

## Scheduling and cost

The GitHub Actions workflow runs on a 30-minute schedule, after relevant main
branch updates, and can also be started manually. The repository must remain
public for GitHub-hosted standard runner usage to remain free under GitHub's
public-repository policy. The job uses existing B2 secrets and writes one small
object, replacing the latest snapshot rather than accumulating hourly archives.

If the workflow fails, B2 retains the previous successful snapshot. The Mac
downloader rejects snapshots older than the configured maximum age.
