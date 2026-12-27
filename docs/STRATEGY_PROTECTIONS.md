# Strategy entry protections

This module implements a small, venue-neutral subset of the protection ideas
documented by Freqtrade. It is an entry gate, not an execution adapter.

## Included rules

- **Cooldown:** block new entries for a pair until a configured duration after
  its most recent closed trade.
- **Stoploss guard:** block entries after a configured number of stop-loss
  exits in a rolling lookback. The scope can be pair-local or global.
- **Low-profit pair:** block a pair when enough recent closed trades exist and
  their arithmetic mean profit ratio is below an operator-defined threshold.

All durations and thresholds are explicit configuration. Zero cooldown
durations disable the corresponding rule. The manager uses the supplied
timestamp, ignores future-dated trade records, and returns the longest active
lock expiry when multiple rules trigger.

## Integration contract

Call ProtectionManager.evaluate_entry immediately before the independent risk
policy approves a new entry. If allowed is false, reject the entry and record
reasons and locked_until in the strategy/event journal. Do not apply this gate
to exits, stop-loss orders, take-profit orders, or risk-reducing actions. The
caller is responsible for loading/persisting closed-trade history and for
serializing concurrent evaluations.

This module does not change the existing Demo permissions or execution path.
It does not submit, cancel, or modify orders. The initial implementation is
deliberately stateless so the protection history can later be backed by the
existing trade journal without introducing a second source of truth.

The low-profit rule uses arithmetic mean profit_ratio across the selected
pair's closed trades. It is a transparent project policy, not a byte-for-byte
reimplementation of Freqtrade internals.

## Limitations

- Closed-trade history must be complete and deduplicated by the caller.
- The module does not persist locks or protect against concurrent calls by
  itself.
- It does not infer stop-loss exit reasons from arbitrary venue status strings.
  Normalize venue/strategy exit reasons before creating ClosedTradeRecord.
- It does not model funding, borrow, liquidation, or derivatives-specific P&L.
