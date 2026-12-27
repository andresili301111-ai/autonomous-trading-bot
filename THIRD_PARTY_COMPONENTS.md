# Third-party component and license notes

This project integrates upstream projects as dependencies or uses them as
architectural references. It does not vendor or copy whole trading applications.

| Component | Intended use | License reported in upstream audit | Integration rule |
|---|---|---|---|
| CCXT | Unified REST exchange API and public market data | MIT | Pin versions; test each venue/market independently. |
| CCXT Pro | Optional exchange WebSocket methods such as `watch_ohlcv` | Commercial/proprietary offering | Not assumed available from the standard CCXT package. |
| Hummingbot | Connector lifecycle, order tracking and reconnect patterns | Apache-2.0 | Reference only; connector modules are coupled to Hummingbot internals. Audit every extracted file and notice first. |
| SQLAlchemy | Relational persistence | MIT | Existing dependency. |
| Alembic | Schema migrations | MIT | Add when production schema migrations are introduced. |
| pybind11 | Python/C++ binding | BSD-style | Existing optional native build direction. |
| Freqtrade | Research/backtesting concepts only | GPL-3.0 | Do not copy/link into distributed product without a separate license decision. |
| vectorbt | Not adopted | Apache-2.0 plus Commons Clause in inspected license | Do not integrate without a separate legal/license decision. |
| NautilusTrader | Event-driven architecture reference only | LGPL-3.0 | Not included as a runtime dependency. |

License names above are an engineering inventory, not legal advice. Before
redistributing binaries or source, verify the exact upstream release, all
transitive dependencies, bundled assets, and required notices.
