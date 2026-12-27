# Mandatory pre-trade market constraints

The production portfolio risk gate now requires exchange market metadata before issuing a Demo execution authorization.

## Checks performed after portfolio policy

- Market metadata must be present and explicitly mark the market active.
- Amount and quote-cost minima must be known; unknown minima reject the order.
- Configured amount, price and quote-cost maxima/minima are enforced.
- Spot notional uses amount × price.
- Linear derivative notional uses contracts × price × contractSize, and the contract size must match the multiplier in the fresh account risk snapshot.
- Inverse or unclassified derivative contracts are rejected until a dedicated inverse notional and settlement-currency model is supplied.

The recommended production wiring is IndependentRiskGate.from_portfolio_policy. That gate fails closed when market metadata is absent or malformed.

## Important boundaries

This increment does not yet apply venue-specific tick/step precision rounding, leverage-setting commands, margin mode, hedge/one-way mode, or reduce-only semantics. Those must be verified by the execution adapter before any order is sent. It also does not claim that public metadata proves Demo order acceptance.
