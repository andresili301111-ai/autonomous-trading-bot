# Run Quantum Terminal Pro locally (no hosting required)

This runs the imported Flask dashboard on your own computer. It does not create a
public website, connect a cloud host, configure an exchange, or enable live
trading.

## Requirements

- macOS, Linux, or Windows with WSL
- Python 3.10 or newer
- Internet access only to download the Python packages on first setup

## Start

From the repository root:

```bash
cd quant-terminal-pro
bash run_local.sh
```

Then open [http://127.0.0.1:8050](http://127.0.0.1:8050).

The script creates a local `venv/` directory and installs the pinned-by-range
runtime requirements there. Later starts reuse that environment.

To use another local port:

```bash
QTP_PORT=8051 bash run_local.sh
```

Stop the server with Ctrl+C.

## Safety defaults

- The server binds to `127.0.0.1`, not `0.0.0.0`.
- Exchange providers are disabled in `dashboard_config.json`.
- Manual trading actions remain disabled.
- The API bridge rejects requests until a token is configured.
- Do not change the bind address to a public interface or expose this Flask
  server through router port forwarding. Remote access needs a separate,
  authenticated deployment design.

This is a local runtime only. The existing Cloudflare PWA does not proxy to this
Flask process, and the dashboard is not remotely accessible while it runs only
on your computer.
