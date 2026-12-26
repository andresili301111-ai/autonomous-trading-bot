# Quantum Terminal API Bridge v0.2

Quantum Terminal Pro can run as a dashboard and as a REST ingestion bridge.
Bots can either write JSON/JSONL files directly or push state through HTTP.

The dashboard still reads the same adapter files:

- `positions_state.json`
- `orders_state.json`
- `trade_events.jsonl`
- `decision_state.json`
- `manual_actions.jsonl`

The API bridge writes to those files for the selected market adapter.

## Authentication

Set an API token before exposing the dashboard outside localhost:

```bash
export QTP_API_TOKEN="change-this-long-random-token"
```

Requests then need one of these headers:

```http
Authorization: Bearer change-this-long-random-token
```

or:

```http
X-QTP-Token: change-this-long-random-token
```

If no token is configured, the API is open. This is acceptable only for local
development or a private VPS protected by firewall rules.

## Status

```bash
curl http://127.0.0.1:8050/api/v1/status
```

## Push positions

```bash
curl -X POST http://127.0.0.1:8050/api/v1/okx/positions \
  -H "Content-Type: application/json" \
  -d '{
    "positions": [
      {
        "symbol": "BTC/USDT:USDT",
        "signal": "LONG",
        "entry": 64217.95,
        "last_price": 64521.8,
        "size": 0.10,
        "sl": 63446.87,
        "tp1": 65148.75,
        "tp2": 66222.75,
        "tp3": 67797.96,
        "regime": "TREND_UP",
        "conf_score": 5.76,
        "open_time": "2026-07-31T10:00:00+00:00"
      }
    ]
  }'
```

The API writes the normalized mapping to the market's configured
`positions_state_file`.

## Push orders

```bash
curl -X POST http://127.0.0.1:8050/api/v1/okx/orders \
  -H "Content-Type: application/json" \
  -d '{"orders":[]}'
```

## Push trade events

```bash
curl -X POST http://127.0.0.1:8050/api/v1/okx/events \
  -H "Content-Type: application/json" \
  -d '{
    "events": [
      {
        "symbol": "BTC/USDT:USDT",
        "event": "position_opened",
        "detail": "demo event"
      }
    ]
  }'
```

Events are appended to the market's configured `trade_events_file`.

## Push metrics / decision state

```bash
curl -X POST http://127.0.0.1:8050/api/v1/okx/metrics \
  -H "Content-Type: application/json" \
  -d '{"BTC/USDT:USDT":{"summary":"demo decision snapshot"}}'
```

## Heartbeat

```bash
curl -X POST http://127.0.0.1:8050/api/v1/okx/heartbeat \
  -H "Content-Type: application/json" \
  -d '{"bot":"Quantum SMC Engine","status":"ok"}'
```

## Poll manual actions

Bots can poll dashboard actions:

```bash
curl http://127.0.0.1:8050/api/v1/okx/actions/pending
```

The response returns recent rows from the configured `manual_actions_file`.
The bot should execute only actions it has not processed before.

## Acknowledge manual actions

```bash
curl -X POST http://127.0.0.1:8050/api/v1/okx/actions/ack \
  -H "Content-Type: application/json" \
  -d '{"id":"manual-action-id","status":"executed","message":"closed 25%"}'
```

Acknowledgements are written to `runtime/manual_action_acks.jsonl`.

## Market keys

The default market keys are:

- `okx`
- `binance`
- `bybit`
- `alpaca`

Only markets enabled in `dashboard_config.json` are available.


## Authentication requirement

All `/api/v1/*` endpoints require a server-side bearer token. Set the environment
variable named by `api.token_env` (default: `QTP_API_TOKEN`) to a strong random
secret before starting the service. If the secret is missing, the bridge returns
HTTP 503 and fails closed; it never silently disables authentication. Send the
secret as `Authorization: Bearer <token>`. Requests with a JSON body are limited
by `api.max_request_bytes` (default 1 MiB) and must use
`Content-Type: application/json`.
