# Public exchange smoke results — 2026-12-27

Source run: https://github.com/andresili301111-ai/autonomous-trading-bot/actions/runs/52084045647

The first live smoke attempt exercised public REST market discovery, ticker,
order book and public WebSocket ticker using CCXT 4.5.99 from a GitHub-hosted
runner. Results are environment-specific:

| Venue/product | Result | Observation |
|---|---|---|
| OKX Spot | Passed | 1,260 active USDT-quoted markets returned; BTC/USDT REST ticker, order book and WebSocket ticker succeeded. |
| OKX Swap | Passed | 573 active USDT-quoted markets returned; BTC/USDT:USDT REST ticker, order book and WebSocket ticker succeeded. |
| Binance Spot | Region blocked | REST returned HTTP 451 with the exchange's restricted-location message. |
| Binance USD-M Futures | Region blocked | REST returned HTTP 451 with the exchange's restricted-location message. |
| Bybit Spot | Region blocked | REST returned HTTP 403; CloudFront stated that access from the runner's country was blocked. |
| Bybit linear Swap | Region blocked | Same HTTP 403 country restriction. |

A region-blocked result is **not** a successful API test and does not prove that
the exchange is unavailable to every user or network. It means this runner
could not verify that product. Do not attempt to bypass regional restrictions.

The successful OKX snapshots are observations from this run, not permanent
market counts or fixed precision constants. Production code must refresh
instrument metadata and enforce the latest per-symbol filters.

## Not yet verified

- Binance and Bybit public REST/WebSocket connectivity from an eligible,
  permitted environment.
- Private Demo API reads (balances, positions and open orders), because no
  Demo API credentials were supplied to the CI environment.
- Venue-specific Demo order-type acceptance and Demo WebSocket account streams.
