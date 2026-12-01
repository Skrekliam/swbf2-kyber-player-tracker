"""Export local SQLite tracker snapshots to a D1-compatible SQL file."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = BASE_DIR / "kyber_tracker.db"
DEFAULT_OUT = BASE_DIR / "cloudflare" / "seed_local_data.sql"


def sql_literal(val: object) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float)):
        return repr(val)
    text = str(val).replace("'", "''")
    return f"'{text}'"


def write_batch_inserts(
    out,
    table: str,
    columns: list[str],
    rows: list[tuple[object, ...]],
    chunk_size: int = 100,
) -> None:
    if not rows:
        return
    cols_sql = ", ".join(columns)
    for start in range(0, len(rows), chunk_size):
        chunk = rows[start : start + chunk_size]
        values_sql = ",\n  ".join(
            "(" + ", ".join(sql_literal(v) for v in row) + ")" for row in chunk
        )
        out.write(f"INSERT OR IGNORE INTO {table} ({cols_sql}) VALUES\n  {values_sql};\n\n")


def export_sqlite_to_sql(
    db_path: Path, out_path: Path, after_id: int = 0
) -> tuple[int, int, int]:
    if not db_path.exists():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")

    conn = sqlite3.connect(str(db_path))
    try:
        snapshots = conn.execute(
            "SELECT id, fetched_ts, fetched_at, total_players, total_capacity, "
            "total_servers, active_servers FROM snapshots WHERE id > ? ORDER BY id ASC",
            (after_id,),
        ).fetchall()
        regions = conn.execute(
            "SELECT snapshot_id, region_code, region_name, players, capacity, "
            "servers, active_servers FROM region_snapshots WHERE snapshot_id > ? "
            "ORDER BY snapshot_id ASC, region_code ASC",
            (after_id,),
        ).fetchall()
        servers = conn.execute(
            "SELECT snapshot_id, server_id, name, creator, region_code, "
            "player_count, max_player_count, mode, map, official, "
            "requires_password, mod_count FROM server_snapshots WHERE snapshot_id > ? "
            "ORDER BY snapshot_id ASC, server_id ASC",
            (after_id,),
        ).fetchall()
    finally:
        conn.close()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as out:
        out.write("-- Exported from local kyber_tracker.db for Cloudflare D1\n\n")
        write_batch_inserts(
            out,
            "snapshots",
            [
                "id",
                "fetched_ts",
                "fetched_at",
                "total_players",
                "total_capacity",
                "total_servers",
                "active_servers",
            ],
            snapshots,
        )
        write_batch_inserts(
            out,
            "region_snapshots",
            [
                "snapshot_id",
                "region_code",
                "region_name",
                "players",
                "capacity",
                "servers",
                "active_servers",
            ],
            regions,
        )
        write_batch_inserts(
            out,
            "server_snapshots",
            [
                "snapshot_id",
                "server_id",
                "name",
                "creator",
                "region_code",
                "player_count",
                "max_player_count",
                "mode",
                "map",
                "official",
                "requires_password",
                "mod_count",
            ],
            servers,
        )

    return len(snapshots), len(regions), len(servers)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export local kyber_tracker.db to a Cloudflare D1 SQL seed file."
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--after-id", type=int, default=0)
    args = parser.parse_args()

    snap_n, reg_n, srv_n = export_sqlite_to_sql(args.db, args.out, after_id=args.after_id)
    print(
        f"Exported {snap_n} snapshots, {reg_n} region rows, {srv_n} server rows -> {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
