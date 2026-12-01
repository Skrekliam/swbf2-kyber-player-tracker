"""SQLite storage and query layer for the Kyber player & server tracker."""

from __future__ import annotations

from contextlib import contextmanager
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from kyber_client import REGION_DISPLAY_NAMES, ServerInfo, build_join_url, group_by_region

RANGE_SECONDS = {
    "1h": 3600,
    "6h": 6 * 3600,
    "24h": 24 * 3600,
    "7d": 7 * 24 * 3600,
    "30d": 30 * 24 * 3600,
    "all": None,
}


@contextmanager
def _connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    """Create SQLite schema and indexes if they do not exist."""
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fetched_ts REAL NOT NULL,
                fetched_at TEXT NOT NULL,
                total_players INTEGER NOT NULL,
                total_capacity INTEGER NOT NULL,
                total_servers INTEGER NOT NULL,
                active_servers INTEGER NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_snapshots_ts
                ON snapshots (fetched_ts);

            CREATE TABLE IF NOT EXISTS region_snapshots (
                snapshot_id INTEGER NOT NULL,
                region_code TEXT NOT NULL,
                region_name TEXT NOT NULL,
                players INTEGER NOT NULL,
                capacity INTEGER NOT NULL,
                servers INTEGER NOT NULL,
                active_servers INTEGER NOT NULL,
                PRIMARY KEY (snapshot_id, region_code),
                FOREIGN KEY (snapshot_id) REFERENCES snapshots (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS server_snapshots (
                snapshot_id INTEGER NOT NULL,
                server_id TEXT NOT NULL,
                name TEXT NOT NULL,
                creator TEXT NOT NULL,
                region_code TEXT NOT NULL,
                player_count INTEGER NOT NULL,
                max_player_count INTEGER NOT NULL,
                mode TEXT NOT NULL,
                map TEXT NOT NULL,
                official INTEGER NOT NULL,
                requires_password INTEGER NOT NULL,
                mod_count INTEGER NOT NULL,
                PRIMARY KEY (snapshot_id, server_id),
                FOREIGN KEY (snapshot_id) REFERENCES snapshots (id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_server_snapshots_server
                ON server_snapshots (server_id, snapshot_id);
            """
        )


def save_snapshot(db_path: Path, servers: list[ServerInfo]) -> int:
    """Persist a single server-list snapshot and its regional/server rows."""
    now = datetime.now(timezone.utc)
    fetched_ts = now.timestamp()
    fetched_at = now.isoformat(timespec="seconds")

    total_players = sum(s.player_count for s in servers)
    total_capacity = sum(s.max_player_count for s in servers)
    total_servers = len(servers)
    active_servers = sum(1 for s in servers if s.player_count > 0)
    grouped = group_by_region(servers)

    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO snapshots (
                fetched_ts, fetched_at, total_players, total_capacity,
                total_servers, active_servers
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                fetched_ts,
                fetched_at,
                total_players,
                total_capacity,
                total_servers,
                active_servers,
            ),
        )
        snapshot_id = int(cur.lastrowid)

        conn.executemany(
            """
            INSERT INTO region_snapshots (
                snapshot_id, region_code, region_name, players,
                capacity, servers, active_servers
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    snapshot_id,
                    code,
                    REGION_DISPLAY_NAMES.get(code, code),
                    players,
                    capacity,
                    len(items),
                    sum(1 for s in items if s.player_count > 0),
                )
                for code, _, players, capacity, items in grouped
            ],
        )

        # Deduplicate server_id defensively within a snapshot
        seen_ids: set[str] = set()
        server_rows = []
        for s in servers:
            if not s.id or s.id in seen_ids:
                continue
            seen_ids.add(s.id)
            server_rows.append(
                (
                    snapshot_id,
                    s.id,
                    s.name,
                    s.creator,
                    s.region_code,
                    s.player_count,
                    s.max_player_count,
                    s.display_mode,
                    s.display_map,
                    int(s.official),
                    int(s.requires_password),
                    s.mod_count,
                )
            )

        conn.executemany(
            """
            INSERT INTO server_snapshots (
                snapshot_id, server_id, name, creator, region_code,
                player_count, max_player_count, mode, map,
                official, requires_password, mod_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            server_rows,
        )

    return snapshot_id


def _downsample_indices(total: int, max_points: int = 360) -> list[int]:
    if total <= max_points:
        return list(range(total))
    step = (total - 1) / (max_points - 1)
    indices = [round(i * step) for i in range(max_points)]
    indices[-1] = total - 1
    return indices


def query_overview(
    db_path: Path,
    range_key: str = "24h",
    limit: int = 0,
    per_region: bool = False,
    min_players: int = 0,
    region_filter: str = "",
    search: str = "",
) -> dict[str, Any]:
    """Build complete dashboard payload from SQLite."""
    seconds = RANGE_SECONDS.get(range_key, RANGE_SECONDS["24h"])
    cutoff_ts = (time.time() - seconds) if seconds is not None else 0.0

    with _connect(db_path) as conn:
        latest = conn.execute(
            "SELECT * FROM snapshots ORDER BY id DESC LIMIT 1"
        ).fetchone()

        if latest is None:
            return {
                "has_data": False,
                "summary": None,
                "history": {"points": [], "regions": {}},
                "regions": [],
                "modes": [],
                "maps": [],
                "groups": [],
                "omitted_total": 0,
            }

        prev = conn.execute(
            "SELECT * FROM snapshots WHERE id < ? ORDER BY id DESC LIMIT 1",
            (latest["id"],),
        ).fetchone()

        all_time_peak = conn.execute(
            "SELECT total_players, fetched_at, fetched_ts FROM snapshots "
            "ORDER BY total_players DESC, id DESC LIMIT 1"
        ).fetchone()

        range_peak = conn.execute(
            "SELECT total_players, fetched_at, fetched_ts FROM snapshots "
            "WHERE fetched_ts >= ? ORDER BY total_players DESC, id DESC LIMIT 1",
            (cutoff_ts,),
        ).fetchone()

        snapshot_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM snapshots"
        ).fetchone()["cnt"]

        hist_rows = conn.execute(
            "SELECT id, fetched_ts, fetched_at, total_players, total_capacity, "
            "total_servers, active_servers FROM snapshots "
            "WHERE fetched_ts >= ? ORDER BY fetched_ts ASC",
            (cutoff_ts,),
        ).fetchall()

        sampled_indices = _downsample_indices(len(hist_rows))
        sampled_rows = [hist_rows[i] for i in sampled_indices]
        sampled_ids = [r["id"] for r in sampled_rows]

        region_series: dict[str, list[int]] = {}
        if sampled_ids:
            placeholders = ",".join("?" for _ in sampled_ids)
            reg_hist_rows = conn.execute(
                f"SELECT snapshot_id, region_code, players FROM region_snapshots "
                f"WHERE snapshot_id IN ({placeholders})",
                sampled_ids,
            ).fetchall()
            by_snap: dict[int, dict[str, int]] = {}
            all_region_codes: set[str] = set()
            for r in reg_hist_rows:
                by_snap.setdefault(r["snapshot_id"], {})[r["region_code"]] = r["players"]
                all_region_codes.add(r["region_code"])

            for code in sorted(all_region_codes):
                region_series[code] = [
                    by_snap.get(sid, {}).get(code, 0) for sid in sampled_ids
                ]

        latest_regions = [
            dict(r)
            for r in conn.execute(
                "SELECT region_code, region_name, players, capacity, servers, active_servers "
                "FROM region_snapshots WHERE snapshot_id = ? "
                "ORDER BY players DESC, servers DESC, region_code ASC",
                (latest["id"],),
            ).fetchall()
        ]

        latest_servers = []
        for r in conn.execute(
            "SELECT server_id, name, creator, region_code, player_count, "
            "max_player_count, mode, map, official, requires_password, mod_count "
            "FROM server_snapshots WHERE snapshot_id = ? "
            "ORDER BY player_count DESC, official DESC, LOWER(name) ASC",
            (latest["id"],),
        ).fetchall():
            item = dict(r)
            item["join_url"] = build_join_url(item["server_id"])
            item["force_join_url"] = build_join_url(item["server_id"], force_join=True)
            latest_servers.append(item)

        mode_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT mode, SUM(player_count) AS players, COUNT(*) AS servers, "
                "SUM(CASE WHEN player_count > 0 THEN 1 ELSE 0 END) AS active_servers "
                "FROM server_snapshots WHERE snapshot_id = ? "
                "GROUP BY mode ORDER BY players DESC, servers DESC LIMIT 10",
                (latest["id"],),
            ).fetchall()
        ]

        map_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT map, SUM(player_count) AS players, COUNT(*) AS servers "
                "FROM server_snapshots WHERE snapshot_id = ? "
                "GROUP BY map ORDER BY players DESC, servers DESC LIMIT 10",
                (latest["id"],),
            ).fetchall()
        ]

    # Filter & group servers for display while keeping global KPIs intact
    filtered = latest_servers
    reg_filter = region_filter.strip().upper()
    if reg_filter:
        filtered = [s for s in filtered if s["region_code"] == reg_filter]
    if min_players > 0:
        filtered = [s for s in filtered if s["player_count"] >= min_players]
    search_q = search.strip().lower()
    if search_q:
        filtered = [
            s
            for s in filtered
            if search_q in s["name"].lower()
            or search_q in s["mode"].lower()
            or search_q in s["map"].lower()
            or search_q in s["creator"].lower()
        ]

    buckets: dict[str, list[dict[str, Any]]] = {}
    for srv in filtered:
        buckets.setdefault(srv["region_code"], []).append(srv)

    groups_raw: list[dict[str, Any]] = []
    for code, items in buckets.items():
        items.sort(
            key=lambda s: (-s["player_count"], -s["official"], s["name"].lower())
        )
        groups_raw.append(
            {
                "region_code": code,
                "region_name": REGION_DISPLAY_NAMES.get(code, code),
                "players": sum(s["player_count"] for s in items),
                "capacity": sum(s["max_player_count"] for s in items),
                "total_servers": len(items),
                "active_servers": sum(1 for s in items if s["player_count"] > 0),
                "items": items,
            }
        )
    groups_raw.sort(
        key=lambda g: (-g["players"], -g["total_servers"], g["region_code"])
    )

    omitted_total = 0
    if limit > 0:
        if per_region:
            for g in groups_raw:
                shown = g["items"][:limit]
                g["omitted"] = len(g["items"]) - len(shown)
                g["servers"] = shown
                omitted_total += g["omitted"]
                del g["items"]
        else:
            ranked = sorted(
                filtered,
                key=lambda s: (-s["player_count"], -s["official"], s["name"].lower()),
            )
            allowed = {s["server_id"] for s in ranked[:limit]}
            for g in groups_raw:
                shown = [s for s in g["items"] if s["server_id"] in allowed]
                g["omitted"] = len(g["items"]) - len(shown)
                g["servers"] = shown
                omitted_total += g["omitted"]
                del g["items"]
    else:
        for g in groups_raw:
            g["omitted"] = 0
            g["servers"] = g["items"]
            del g["items"]

    delta_players = (
        latest["total_players"] - prev["total_players"] if prev is not None else None
    )

    return {
        "has_data": True,
        "summary": {
            "snapshot_id": latest["id"],
            "fetched_ts": latest["fetched_ts"],
            "fetched_at": latest["fetched_at"],
            "total_players": latest["total_players"],
            "total_capacity": latest["total_capacity"],
            "total_servers": latest["total_servers"],
            "active_servers": latest["active_servers"],
            "delta_players": delta_players,
            "snapshot_count": snapshot_count,
            "range_peak": dict(range_peak) if range_peak else None,
            "all_time_peak": dict(all_time_peak) if all_time_peak else None,
        },
        "history": {
            "points": [
                {
                    "ts": r["fetched_ts"],
                    "at": r["fetched_at"],
                    "players": r["total_players"],
                    "capacity": r["total_capacity"],
                    "servers": r["total_servers"],
                    "active_servers": r["active_servers"],
                }
                for r in sampled_rows
            ],
            "regions": region_series,
        },
        "regions": latest_regions,
        "modes": mode_rows,
        "maps": map_rows,
        "groups": groups_raw,
        "filtered_server_count": len(filtered),
        "omitted_total": omitted_total,
    }


def query_server_history(
    db_path: Path, server_id: str, range_key: str = "24h"
) -> dict[str, Any]:
    """Return historical player counts and map/mode snapshots for one server."""
    seconds = RANGE_SECONDS.get(range_key, RANGE_SECONDS["24h"])
    cutoff_ts = (time.time() - seconds) if seconds is not None else 0.0

    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT s.fetched_ts, s.fetched_at, ss.name, ss.creator, ss.region_code,
                   ss.player_count, ss.max_player_count, ss.mode, ss.map,
                   ss.official, ss.requires_password, ss.mod_count
            FROM server_snapshots ss
            JOIN snapshots s ON s.id = ss.snapshot_id
            WHERE ss.server_id = ? AND s.fetched_ts >= ?
            ORDER BY s.fetched_ts ASC
            """,
            (server_id, cutoff_ts),
        ).fetchall()

    if not rows:
        return {"found": False, "server_id": server_id, "points": []}

    sampled = [rows[i] for i in _downsample_indices(len(rows), max_points=300)]
    latest = rows[-1]
    peak = max(rows, key=lambda r: r["player_count"])

    return {
        "found": True,
        "server_id": server_id,
        "name": latest["name"],
        "creator": latest["creator"],
        "region_code": latest["region_code"],
        "region_name": REGION_DISPLAY_NAMES.get(
            latest["region_code"], latest["region_code"]
        ),
        "current_players": latest["player_count"],
        "max_players": latest["max_player_count"],
        "mode": latest["mode"],
        "map": latest["map"],
        "official": bool(latest["official"]),
        "requires_password": bool(latest["requires_password"]),
        "mod_count": int(latest["mod_count"]),
        "join_url": build_join_url(server_id),
        "force_join_url": build_join_url(server_id, force_join=True),
        "peak_players": peak["player_count"],
        "peak_at": peak["fetched_at"],
        "points": [
            {
                "ts": r["fetched_ts"],
                "at": r["fetched_at"],
                "players": r["player_count"],
                "max_players": r["max_player_count"],
                "mode": r["mode"],
                "map": r["map"],
            }
            for r in sampled
        ],
    }
