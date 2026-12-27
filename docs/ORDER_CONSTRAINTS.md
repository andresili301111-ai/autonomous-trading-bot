# Market order constraint checks

`autotrader.order_constraints` provides a read-only validation layer for a
proposed amount and price using CCXT market metadata:

- inactive-market rejection;
- minimum and maximum base amount;
- minimum and maximum quote cost;
- explicit reporting of missing minimum constraints.

The default policy is fail-closed: if either minimum amount or minimum cost is
missing, the result is rejected with an `*_unknown` violation. Callers may set
`require_known_minima=False` only when they deliberately want to accept an
incomplete metadata snapshot while still receiving its unknown fields.

All order values must be finite positive `Decimal` instances. Market limit
values may be Decimal, integer, or decimal strings; binary floats are rejected.

## Important boundaries

- Estimated cost is `amount * price`. This is not sufficient for every
  derivative contract: contract size, settlement currency, inverse contracts,
  and venue-specific rules need a dedicated adapter check.
- Precision/tick-size formatting is not inferred because CCXT precision mode
  varies by exchange. Use the exchange's supported precision formatter and
  official venue rules before any future order submission.
- This module does not place, cancel, or sign orders and does not access
  credentials. It is not a substitute for a final pre-trade risk gate.
