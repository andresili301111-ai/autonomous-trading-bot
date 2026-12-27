"""OKX Demo adapters; CCXT sandbox switch sets OKX simulated-trading mode."""
from __future__ import annotations

from autotrader.exchanges.ccxt_base import ReadOnlyDemoCCXTAdapter


class OKXDemoAdapter(ReadOnlyDemoCCXTAdapter):
    exchange_id = "okx"
    demo_switch = "set_sandbox_mode"
    requires_password = True


class OKXSpotDemoAdapter(OKXDemoAdapter):
    def __init__(self, **kwargs):
        super().__init__(market_type="spot", **kwargs)


class OKXDerivativesDemoAdapter(OKXDemoAdapter):
    def __init__(self, *, market_type: str = "swap", **kwargs):
        if market_type not in {"swap", "future"}:
            raise ValueError("OKX derivatives market_type must be swap or future")
        super().__init__(market_type=market_type, **kwargs)
