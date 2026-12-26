# Installation

This guide assumes Ubuntu on AWS EC2.

## 1. Upload Files

Copy the project folder to:

```bash
/home/ubuntu/quant/dashboard
```

If you received a ZIP, extract the full ZIP first. Do not copy only `app.py`.
The dashboard needs the whole folder: `templates`, `static`, `assets`, `docs`,
`examples`, `scripts`, `requirements.txt`, and the Python files.

Example:

```bash
cd /home/ubuntu
python3 - <<'PY'
import zipfile
z = "/home/ubuntu/quantum-terminal-pro-dashboard-api-bridge-v0.2.0-no-systemctl.zip"
out = "/tmp/qtp_dashboard"
with zipfile.ZipFile(z) as f:
    f.extractall(out)
print("ZIP extracted to", out)
PY

mkdir -p /home/ubuntu/quant/dashboard
cp -a /tmp/qtp_dashboard/. /home/ubuntu/quant/dashboard/
cd /home/ubuntu/quant/dashboard
ls -lh app.py api_bridge.py dashboard_config.json requirements.txt scripts
```

## 2. Install Dependencies

```bash
cd /home/ubuntu/quant/dashboard
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```

## 3. Configure Adapters

For the standard OKX Quant bot layout, use the helper:

```bash
cd /home/ubuntu/quant/dashboard
./venv/bin/python scripts/configure_okx_quant.py --bot-root /home/ubuntu/quant
```

It sets OKX to:

```json
"positions_state_file": "/home/ubuntu/quant/positions_state.json",
"manual_actions_file": "/home/ubuntu/quant/manual_actions.jsonl",
"orders_state_file": "/home/ubuntu/quant/orders_state.json",
"decision_state_file": "/home/ubuntu/quant/decision_state.json",
"trade_events_file": "/home/ubuntu/quant/trade_events.jsonl"
```

It also creates missing optional state files safely.

Manual config path:

```bash
cp examples/dashboard_config.example.json dashboard_config.json
nano dashboard_config.json
```

Set the bot paths:

```json
"positions_state_file": "/home/ubuntu/quant/positions_state.json",
"manual_actions_file": "/home/ubuntu/quant/manual_actions.jsonl"
```

Enable the market you need:

```json
"enabled": true
```

Disable unused markets:

```json
"enabled": false
```

## 4. Test Locally

```bash
cd /home/ubuntu/quant/dashboard
./venv/bin/python -m py_compile app.py data_providers.py funding_engine.py
./venv/bin/python app.py
```

Open:

```text
http://SERVER_IP:8050/manager
```

## 5. Run Manually in the Background

Start the dashboard without systemd:

```bash
cd /home/ubuntu/quant/dashboard
scripts/run_dashboard.sh
```

Health check:

```bash
scripts/healthcheck.sh
```

Expected:

```text
MANAGER HTTP 200
API HTTP 200
```

Stop it manually when needed:

```bash
scripts/stop_dashboard.sh
```

If port `8050` is already busy, check what is running:

```bash
ss -ltnp | grep ':8050' || echo '8050 is free'
ps aux | grep '[p]ython app.py'
```

## 6. Open Firewall

For quick testing, allow TCP `8050` only from your own IP in the EC2 security
group.

For production, use nginx + HTTPS + authentication or an SSH tunnel.

## 7. Manual Action Test

In paper mode, click `Close 25%` on a test position. Confirm the bot writes a
processed row:

```bash
tail -3 /home/ubuntu/quant/manual_actions.processed.jsonl
```

If no position exists, a safe result is:

```text
position_not_found
```
