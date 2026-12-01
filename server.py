"""Flask web server, background Kyber poller, and SQLite API."""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import time
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, render_template, request, send_from_directory

from badges import render_players_badge, render_region_badge, render_summary_card
from db import init_db, query_overview, query_server_history, save_snapshot
from kyber_client import DEFAULT_HOSTS, fetch_servers, resolve_base_url

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "kyber_tracker.db"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("kyber_tracker")


class PollerState:
    """Thread-safe state shared between the background poller and Flask routes."""

    def __init__(
        self,
        db_path: Path,
        base_url: str,
        interval_minutes: float,
        default_limit: int,
        default_per_region: bool,
    ) -> None:
        self.db_path = db_path
        self.base_url = base_url
        self.interval_minutes = interval_minutes
        self.default_limit = default_limit
        self.default_per_region = default_per_region

        self._fetch_lock = threading.Lock()
        self._stop_event = threading.Event()
        self.next_fetch_ts: float | None = None
        self.last_error: str | None = None
        self.is_fetching: bool = False

    def fetch_once(self) -> dict[str, Any]:
        with self._fetch_lock:
            self.is_fetching = True
            try:
                servers = fetch_servers(self.base_url)
                snapshot_id = save_snapshot(self.db_path, servers)
                self.last_error = None
                total_players = sum(s.player_count for s in servers)
                log.info(
                    "Saved snapshot #%d: %d players across %d servers",
                    snapshot_id,
                    total_players,
                    len(servers),
                )
                return {
                    "ok": True,
                    "snapshot_id": snapshot_id,
                    "total_players": total_players,
                    "total_servers": len(servers),
                }
            except Exception as exc:
                self.last_error = str(exc)
                log.warning("Fetch failed: %s", exc)
                return {"ok": False, "error": str(exc)}
            finally:
                self.is_fetching = False
                self.next_fetch_ts = time.time() + self.interval_minutes * 60.0

    def start_background_loop(self) -> threading.Thread:
        def _loop() -> None:
            while not self._stop_event.is_set():
                self.fetch_once()
                self._stop_event.wait(self.interval_minutes * 60.0)

        thread = threading.Thread(target=_loop, name="kyber-poller", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        self._stop_event.set()


def create_app(state: PollerState) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
    )

    @app.get("/")
    def index() -> str:
        return render_template(
            "dashboard.html",
            default_limit=state.default_limit,
            default_per_region=int(state.default_per_region),
            interval_minutes=state.interval_minutes,
        )

    @app.get("/api/overview")
    def api_overview():
        range_key = request.args.get("range", "24h")
        try:
            limit = max(0, int(request.args.get("limit", state.default_limit)))
        except ValueError:
            limit = state.default_limit
        per_region_arg = request.args.get("per_region")
        if per_region_arg is None:
            per_region = state.default_per_region
        else:
            per_region = per_region_arg in ("1", "true", "True")
        try:
            min_players = max(0, int(request.args.get("min_players", 0)))
        except ValueError:
            min_players = 0
        region_filter = request.args.get("region", "")
        search = request.args.get("search", "")

        data = query_overview(
            db_path=state.db_path,
            range_key=range_key,
            limit=limit,
            per_region=per_region,
            min_players=min_players,
            region_filter=region_filter,
            search=search,
        )
        data["poller"] = {
            "interval_minutes": state.interval_minutes,
            "next_fetch_ts": state.next_fetch_ts,
            "is_fetching": state.is_fetching,
            "last_error": state.last_error,
            "base_url": state.base_url,
            "db_path": str(state.db_path),
            "default_limit": state.default_limit,
            "default_per_region": state.default_per_region,
        }
        return jsonify(data)

    @app.get("/api/server/<server_id>/history")
    def api_server_history(server_id: str):
        range_key = request.args.get("range", "24h")
        return jsonify(query_server_history(state.db_path, server_id, range_key))

    @app.post("/api/refresh")
    def api_refresh():
        result = state.fetch_once()
        status_code = 200 if result.get("ok") else 502
        return jsonify(result), status_code

    @app.get("/api/health")
    def api_health():
        return jsonify(
            {
                "status": "ok",
                "last_error": state.last_error,
                "next_fetch_ts": state.next_fetch_ts,
            }
        )

    def _svg_response(svg: str) -> Response:
        return Response(
            svg,
            status=200,
            mimetype="image/svg+xml",
            headers={"Cache-Control": "public, max-age=60, s-maxage=60"},
        )

    @app.get("/badge/players.svg")
    def badge_players():
        data = query_overview(state.db_path, range_key="1h")
        return _svg_response(render_players_badge(data))

    @app.get("/badge/summary.svg")
    def badge_summary():
        data = query_overview(state.db_path, range_key="1h")
        return _svg_response(render_summary_card(data))

    @app.get("/badge/region/<code>.svg")
    def badge_region(code: str):
        data = query_overview(state.db_path, range_key="1h")
        return _svg_response(render_region_badge(data, code))

    @app.get("/robots.txt")
    def robots_txt():
        return Response("User-agent: *\nAllow: /\n", mimetype="text/plain")

    @app.get("/og-image.png")
    def og_image():
        return send_from_directory(str(BASE_DIR / "static"), "og-image.png")

    return app


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Kyber SQLite Tracker Server & Rich Web Dashboard"
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="HTTP bind host (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8050,
        help="HTTP bind port (default: 8050).",
    )
    parser.add_argument(
        "-n",
        "--interval",
        type=float,
        default=5.0,
        help="Background fetch interval in minutes (default: 5).",
    )
    parser.add_argument(
        "-l",
        "--limit",
        type=int,
        default=50,
        help="Default max servers shown in dashboard (0 = all, default: 50).",
    )
    parser.add_argument(
        "--per-region",
        action="store_true",
        help="Default to applying --limit per region instead of globally.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"SQLite database path (default: {DEFAULT_DB_PATH}).",
    )
    parser.add_argument(
        "--env",
        choices=sorted(DEFAULT_HOSTS.keys()),
        default="prod",
        help="Kyber API environment (default: prod).",
    )
    parser.add_argument(
        "--url",
        type=str,
        default="",
        help="Override full Kyber API base URL.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.interval <= 0:
        print("Error: --interval must be greater than 0.", file=sys.stderr)
        return 2
    if args.limit < 0:
        print("Error: --limit must be >= 0.", file=sys.stderr)
        return 2

    init_db(args.db)
    base_url = resolve_base_url(args.env, args.url)

    state = PollerState(
        db_path=args.db,
        base_url=base_url,
        interval_minutes=args.interval,
        default_limit=args.limit,
        default_per_region=args.per_region,
    )
    state.start_background_loop()

    app = create_app(state)
    log.info(
        "Starting Kyber Dashboard at http://%s:%d (polling every %g min, db=%s)",
        args.host,
        args.port,
        args.interval,
        args.db,
    )
    try:
        app.run(host=args.host, port=args.port, debug=False, use_reloader=False)
    finally:
        state.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
