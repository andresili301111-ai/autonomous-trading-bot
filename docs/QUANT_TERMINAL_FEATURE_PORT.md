# Quant Terminal feature assessment and independent implementation

The upstream dashboard repository in PR #16 declares all rights reserved. No
source files, templates, styles, images, or copied implementation from that
repository are included here. This document records feature ideas and the
independent implementation boundary.

## Added in this branch

- Read-only CCXT public market-data adapter for OHLCV and market metadata.
- Spot, swap, and future market filtering through normalized market metadata.
- Explicit sandbox selection before the first exchange API call.
- Public funding-rate fetch boundary where supported by an exchange.
- Funding-rate z-score classification, crowding, and directional cost labels.
- OHLCV diagnostics for duplicates, ordering, missing intervals, and zero volume.
- Unit tests using a fake exchange; tests need no credentials or network access.

## Deliberately not imported

- Flask dashboard and UI assets: duplicates the existing web application and
  carry upstream proprietary code.
- Upstream API bridge and file-based command queue: not a trading engine and
  would create a second control plane.
- External bot state-file formats: not a canonical state contract here.
- Upstream screenshots, logos, templates, CSS, and JavaScript.
- Upstream funding-engine source: the local implementation is independently authored.

## Safety boundary

The CCXT adapter has no credential parameters and exposes no create-order,
cancel-order, transfer, withdrawal, or account-private methods. It is for public
market research only. It does not imply that Bybit, Binance, or OKX Demo trading
is connected. Private Demo execution requires a separate adapter, dedicated
Demo credentials, exchange-specific capability checks, risk gates, and
reconciliation before it can be enabled.

## Install

Install the optional public market-data dependency with:

    python -m pip install -e ".[exchange-data]"
