# SWBF2 KYBER — Live Player Count & Server Tracker

Tracks **Star Wars Battlefront II (2017) KYBER** online players and servers using Kyber's public gRPC `ServerBrowser.GetServers` endpoint (`api-rpc.prod.kyber.gg:443`), stores historical snapshots in SQLite / Cloudflare D1, and serves an interactive web dashboard with `kl://` launcher deep links.

## Live Player Count (Auto-Updated)

**Live Dashboard:** https://kyber-player-tracker.kyberstats.workers.dev

[![KYBER Online Players](https://kyber-player-tracker.kyberstats.workers.dev/badge/players.svg)](https://kyber-player-tracker.kyberstats.workers.dev)
[![Europe (EU)](https://kyber-player-tracker.kyberstats.workers.dev/badge/region/EU.svg)](https://kyber-player-tracker.kyberstats.workers.dev)
[![North America (NA)](https://kyber-player-tracker.kyberstats.workers.dev/badge/region/NA.svg)](https://kyber-player-tracker.kyberstats.workers.dev)
[![Oceania (OC)](https://kyber-player-tracker.kyberstats.workers.dev/badge/region/OC.svg)](https://kyber-player-tracker.kyberstats.workers.dev)
[![South America (SA)](https://kyber-player-tracker.kyberstats.workers.dev/badge/region/SA.svg)](https://kyber-player-tracker.kyberstats.workers.dev)
[![Asia (AS)](https://kyber-player-tracker.kyberstats.workers.dev/badge/region/AS.svg)](https://kyber-player-tracker.kyberstats.workers.dev)

[![KYBER Live Status Card](https://kyber-player-tracker.kyberstats.workers.dev/badge/summary.svg)](https://kyber-player-tracker.kyberstats.workers.dev)

### SVG Image Endpoints
Both the local Flask server and Cloudflare Worker expose live SVG endpoints (`image/svg+xml`, 60s cache) for READMEs and status pages:
- `/badge/summary.svg` — Full dark-mode regional summary card
- `/badge/players.svg` — Total online players & active server pill
- `/badge/region/<CODE>.svg` — Per-region pill (`EU`, `NA`, `OC`, `SA`, `AS`, `AF`)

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
