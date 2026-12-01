# Kyber Player & Server Tracker

Tracks Star Wars Battlefront II (Kyber) online players and servers using Kyber's unauthenticated gRPC `ServerBrowser.GetServers` endpoint (`api-rpc.prod.kyber.gg:443`), stores historical snapshots in SQLite, and serves an interactive web dashboard (locally via Flask or serverlessly on Cloudflare Workers + D1).

## Setup (Local Python + SQLite)

```bash
pip install -r requirements.txt
```

## Web Server & SQLite Dashboard

Starts the Flask server on `http://127.0.0.1:8050`, stores snapshots in SQLite (`kyber_tracker.db`), and fetches every **N** minutes in the background:

```bash
# Default: fetch every 5 minutes, show top 50 servers, serve on http://127.0.0.1:8050
python server.py

# Fetch every 2 minutes, limit to 10 servers per region, custom port
python server.py --interval 2 --limit 10 --per-region --port 8080

# Show all servers by default, custom SQLite path
python server.py --limit 0 --db data/kyber.db
```

### Dashboard Features
- **Live KPIs**: Online players (with delta vs previous fetch), populated/total servers, slot utilization, range peak, and all-time peak.
- **Interactive Time-Series Chart**: Total + per-region player counts over `1H`, `6H`, `24H`, `7D`, `30D`, and `ALL`.
- **Regional & Mode/Map Breakdowns**: Doughnut chart and top game modes & maps.
- **Servers Grouped by Region**: Search, region pills, configurable limit (global or per-region), populated-only toggle, and click any server for its historical player chart & map/mode activity.
- **Kyber Launcher Deep Links (`kl://`)**: One-click **Join** and **Copy Link** actions on every server row (`kl://join_server?server_id=...`), plus **Open in Kyber** and **Force Join** (`&force_join=1`) inside the server detail modal.
- **Manual Refresh**: Trigger an immediate fetch at any time via **Fetch Now** (`POST /api/refresh`).

## Standalone Terminal CLI

If you prefer terminal output without running the web server:

```bash
python tracker.py --interval 5 --limit 20
```

## Cloudflare Free-Tier Deployment (Workers + D1)

A serverless TypeScript port for Cloudflare Workers + D1 (SQLite) + Cron Triggers lives in [cloudflare/README.md](cloudflare/README.md).
