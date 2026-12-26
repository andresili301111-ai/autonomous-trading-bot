# Financial Dashboard Benchmark Notes

Reference reviewed: <https://www.qlik.com/us/dashboard-examples/financial-dashboards>

The product direction is to move Quantum Terminal Pro beyond a position table and
into a finance-style control layer. The dashboard now includes an Executive
Snapshot designed around these product patterns:

- Executive KPI layer: open positions, open PnL, open risk, orders, trade events,
  and data quality.
- Data source visibility: each connected state file reports missing, stale,
  warm, or fresh status.
- Drill-down workflow: the summary routes users into Overview, Trade Manager,
  Analytics, Diagnostics, and Funding.
- Multi-source readiness: the layer works across OKX, Binance, Bybit, Alpaca,
  and future custom adapters.
- Operational trust: freshness and missing-source states are visible instead of
  silently showing incomplete data.

Runtime rule: the distributable remains no-systemctl. Users start and stop the
dashboard manually or through their own process manager.
