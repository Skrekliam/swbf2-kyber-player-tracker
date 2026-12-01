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
