# Trade Visualizer

`trade_visualizer.py` generates optional market context charts for Quantum
Terminal Pro.

It can create:

- BTC trend direction with EMA + RSI
- BTC dominance
- total crypto market cap
- Fear & Greed index
- funding rate when an exchange object is supplied
- order book imbalance when an exchange object is supplied

## Manual test

Install optional chart dependencies first:

```bash
cd /home/ubuntu/quant/dashboard
source venv/bin/activate
pip install --no-cache-dir -r requirements-visualizer.txt
```

```bash
cd /home/ubuntu/quant/dashboard
source venv/bin/activate
python3 - <<'PY'
from trade_visualizer import TradeVisualizer

v = TradeVisualizer("/home/ubuntu/quant/dashboard/trade_charts")
charts = v.generate_comprehensive_report()
print("CHARTS:", charts)
PY
```

Without an exchange object, funding and order book charts are skipped.

## Bot integration

```python
from trade_visualizer import send_comprehensive_market_report

send_comprehensive_market_report(exchange_obj=exchange, symbol="BTC/USDT:USDT")
```

Telegram environment variables are optional:

```bash
SNIPER_TELEGRAM_TOKEN=
SNIPER_TELEGRAM_CHAT_ID=
SNIPER_TELEGRAM_TOKEN_EN=
SNIPER_TELEGRAM_CHAT_ID_EN=
```
