/**
 * Cloudflare D1 (SQLite) persistence and dashboard query layer.
 */

import {
  REGION_DISPLAY_NAMES,
  ServerInfo,
  buildJoinUrl,
  groupByRegion,
} from "./kyber";

const RANGE_SECONDS: Record<string, number | null> = {
  "1h": 3600,
  "6h": 6 * 3600,
  "24h": 24 * 3600,
  "7d": 7 * 24 * 3600,
  "30d": 30 * 24 * 3600,
  all: null,
};

interface SnapshotRow {
  id: number;
  fetched_ts: number;
  fetched_at: string;
  total_players: number;
  total_capacity: number;
  total_servers: number;
  active_servers: number;
}

interface PeakRow {
  total_players: number;
  fetched_at: string;
  fetched_ts: number;
}

interface RegionSnapshotRow {
  region_code: string;
  region_name: string;
  players: number;
  capacity: number;
  servers: number;
  active_servers: number;
}

interface ServerSnapshotRow {
  server_id: string;
  name: string;
  creator: string;
  region_code: string;
  player_count: number;
  max_player_count: number;
  mode: string;
  map: string;
  official: number;
  requires_password: number;
  mod_count: number;
}

export async function saveSnapshot(
  db: D1Database,
  servers: ServerInfo[],
): Promise<number> {
  const now = new Date();
  const fetchedTs = now.getTime() / 1000;
  const fetchedAt = now.toISOString().replace(/\.\d{3}Z$/, "Z");

  const totalPlayers = servers.reduce((sum, s) => sum + s.playerCount, 0);
  const totalCapacity = servers.reduce((sum, s) => sum + s.maxPlayerCount, 0);
  const totalServers = servers.length;
  const activeServers = servers.filter((s) => s.playerCount > 0).length;
  const grouped = groupByRegion(servers);

  const insertSnap = await db
    .prepare(
      `INSERT INTO snapshots (
        fetched_ts, fetched_at, total_players, total_capacity,
        total_servers, active_servers
      ) VALUES (?, ?, ?, ?, ?, ?)`,
    )
    .bind(
      fetchedTs,
      fetchedAt,
      totalPlayers,
      totalCapacity,
      totalServers,
      activeServers,
    )
    .run();

  const snapshotId = Number(insertSnap.meta.last_row_id);
  const statements: D1PreparedStatement[] = [];

  const regionStmt = db.prepare(
    `INSERT INTO region_snapshots (
      snapshot_id, region_code, region_name, players,
      capacity, servers, active_servers
    ) VALUES (?, ?, ?, ?, ?, ?, ?)`,
  );
  for (const g of grouped) {
    statements.push(
      regionStmt.bind(
        snapshotId,
        g.regionCode,
        g.regionName,
        g.players,
        g.capacity,
        g.servers.length,
        g.activeServers,
      ),
    );
  }

  const serverStmt = db.prepare(
    `INSERT INTO server_snapshots (
      snapshot_id, server_id, name, creator, region_code,
      player_count, max_player_count, mode, map,
      official, requires_password, mod_count
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
  );
  const seenIds = new Set<string>();
  for (const s of servers) {
    if (!s.id || seenIds.has(s.id)) continue;
    seenIds.add(s.id);
    statements.push(
      serverStmt.bind(
        snapshotId,
        s.id,
        s.name,
        s.creator,
        s.regionCode,
        s.playerCount,
        s.maxPlayerCount,
        s.displayMode,
        s.displayMap,
        s.official ? 1 : 0,
        s.requiresPassword ? 1 : 0,
        s.modCount,
      ),
    );
  }

  if (statements.length > 0) {
    await db.batch(statements);
  }

  return snapshotId;
}

export async function pruneOldSnapshots(
  db: D1Database,
  retentionDays: number,
): Promise<void> {
  if (retentionDays <= 0) return;
  const cutoffTs = Date.now() / 1000 - retentionDays * 86400;
  await db
    .prepare("DELETE FROM snapshots WHERE fetched_ts < ?")
    .bind(cutoffTs)
    .run();
}

function downsampleIndices(total: number, maxPoints = 360): number[] {
  if (total <= maxPoints) {
    return Array.from({ length: total }, (_, i) => i);
  }
  const step = (total - 1) / (maxPoints - 1);
  const indices = Array.from({ length: maxPoints }, (_, i) =>
    Math.round(i * step),
  );
  indices[indices.length - 1] = total - 1;
  return indices;
}

export interface OverviewQuery {
  rangeKey: string;
  limit: number;
  perRegion: boolean;
  minPlayers: number;
  regionFilter: string;
  search: string;
}

export async function queryOverview(db: D1Database, opts: OverviewQuery) {
  const seconds =
    opts.rangeKey in RANGE_SECONDS
      ? RANGE_SECONDS[opts.rangeKey]
      : RANGE_SECONDS["24h"];
  const cutoffTs = seconds !== null ? Date.now() / 1000 - seconds : 0;

  const latest = await db
    .prepare("SELECT * FROM snapshots ORDER BY id DESC LIMIT 1")
    .first<SnapshotRow>();

  if (!latest) {
    return {
      has_data: false,
      summary: null,
      history: { points: [], regions: {} },
      regions: [],
      modes: [],
      maps: [],
      groups: [],
      filtered_server_count: 0,
      omitted_total: 0,
    };
  }

  const [
    prev,
    allTimePeak,
    rangePeak,
    countRow,
    histResult,
    regHistResult,
    latestRegionsRes,
    latestServersRes,
    modesRes,
    mapsRes,
  ] = await Promise.all([
    db
      .prepare("SELECT * FROM snapshots WHERE id < ? ORDER BY id DESC LIMIT 1")
      .bind(latest.id)
      .first<SnapshotRow>(),
    db
      .prepare(
        "SELECT total_players, fetched_at, fetched_ts FROM snapshots ORDER BY total_players DESC, id DESC LIMIT 1",
      )
      .first<PeakRow>(),
    db
      .prepare(
        "SELECT total_players, fetched_at, fetched_ts FROM snapshots WHERE fetched_ts >= ? ORDER BY total_players DESC, id DESC LIMIT 1",
      )
      .bind(cutoffTs)
      .first<PeakRow>(),
    db.prepare("SELECT COUNT(*) AS cnt FROM snapshots").first<{ cnt: number }>(),
    db
      .prepare(
        "SELECT id, fetched_ts, fetched_at, total_players, total_capacity, total_servers, active_servers FROM snapshots WHERE fetched_ts >= ? ORDER BY fetched_ts ASC",
      )
      .bind(cutoffTs)
      .all<SnapshotRow>(),
    db
      .prepare(
        `SELECT rs.snapshot_id, rs.region_code, rs.players
         FROM region_snapshots rs
         JOIN snapshots s ON s.id = rs.snapshot_id
         WHERE s.fetched_ts >= ?`,
      )
      .bind(cutoffTs)
      .all<{ snapshot_id: number; region_code: string; players: number }>(),
    db
      .prepare(
        "SELECT region_code, region_name, players, capacity, servers, active_servers FROM region_snapshots WHERE snapshot_id = ? ORDER BY players DESC, servers DESC, region_code ASC",
      )
      .bind(latest.id)
      .all<RegionSnapshotRow>(),
    db
      .prepare(
        "SELECT server_id, name, creator, region_code, player_count, max_player_count, mode, map, official, requires_password, mod_count FROM server_snapshots WHERE snapshot_id = ? ORDER BY player_count DESC, official DESC, LOWER(name) ASC",
      )
      .bind(latest.id)
      .all<ServerSnapshotRow>(),
    db
      .prepare(
        "SELECT mode, SUM(player_count) AS players, COUNT(*) AS servers, SUM(CASE WHEN player_count > 0 THEN 1 ELSE 0 END) AS active_servers FROM server_snapshots WHERE snapshot_id = ? GROUP BY mode ORDER BY players DESC, servers DESC LIMIT 10",
      )
      .bind(latest.id)
      .all<{
        mode: string;
        players: number;
        servers: number;
        active_servers: number;
      }>(),
    db
      .prepare(
        "SELECT map, SUM(player_count) AS players, COUNT(*) AS servers FROM server_snapshots WHERE snapshot_id = ? GROUP BY map ORDER BY players DESC, servers DESC LIMIT 10",
      )
      .bind(latest.id)
      .all<{ map: string; players: number; servers: number }>(),
  ]);

  const histRows = histResult.results ?? [];
  const sampledRows = downsampleIndices(histRows.length).map(
    (i) => histRows[i],
  );
  const sampledIds = sampledRows.map((r) => r.id);
  const sampledSet = new Set(sampledIds);

  const bySnap = new Map<number, Record<string, number>>();
  const allRegionCodes = new Set<string>();
  for (const r of regHistResult.results ?? []) {
    if (!sampledSet.has(r.snapshot_id)) continue;
    let map = bySnap.get(r.snapshot_id);
    if (!map) {
      map = {};
      bySnap.set(r.snapshot_id, map);
    }
    map[r.region_code] = r.players;
    allRegionCodes.add(r.region_code);
  }

  const regionSeries: Record<string, number[]> = {};
  for (const code of Array.from(allRegionCodes).sort()) {
    regionSeries[code] = sampledIds.map(
      (sid) => bySnap.get(sid)?.[code] ?? 0,
    );
  }

  const latestServers = (latestServersRes.results ?? []).map((r) => ({
    ...r,
    join_url: buildJoinUrl(r.server_id),
    force_join_url: buildJoinUrl(r.server_id, true),
  }));

  let filtered = latestServers;
  const regFilter = opts.regionFilter.trim().toUpperCase();
  if (regFilter) {
    filtered = filtered.filter((s) => s.region_code === regFilter);
  }
  if (opts.minPlayers > 0) {
    filtered = filtered.filter((s) => s.player_count >= opts.minPlayers);
  }
  const searchQ = opts.search.trim().toLowerCase();
  if (searchQ) {
    filtered = filtered.filter(
      (s) =>
        s.name.toLowerCase().includes(searchQ) ||
        s.mode.toLowerCase().includes(searchQ) ||
        s.map.toLowerCase().includes(searchQ) ||
        s.creator.toLowerCase().includes(searchQ),
    );
  }

  const buckets = new Map<string, typeof filtered>();
  for (const srv of filtered) {
    const list = buckets.get(srv.region_code);
    if (list) list.push(srv);
    else buckets.set(srv.region_code, [srv]);
  }

  const groupsRaw = Array.from(buckets.entries()).map(([code, items]) => {
    items.sort(
      (a, b) =>
        b.player_count - a.player_count ||
        b.official - a.official ||
        a.name.toLowerCase().localeCompare(b.name.toLowerCase()),
    );
    return {
      region_code: code,
      region_name: REGION_DISPLAY_NAMES[code] ?? code,
      players: items.reduce((sum, s) => sum + s.player_count, 0),
      capacity: items.reduce((sum, s) => sum + s.max_player_count, 0),
      total_servers: items.length,
      active_servers: items.filter((s) => s.player_count > 0).length,
      items,
    };
  });

  groupsRaw.sort(
    (a, b) =>
      b.players - a.players ||
      b.total_servers - a.total_servers ||
      a.region_code.localeCompare(b.region_code),
  );

  let omittedTotal = 0;
  let groups;
  if (opts.limit > 0) {
    if (opts.perRegion) {
      groups = groupsRaw.map((g) => {
        const shown = g.items.slice(0, opts.limit);
        const omitted = g.items.length - shown.length;
        omittedTotal += omitted;
        return {
          region_code: g.region_code,
          region_name: g.region_name,
          players: g.players,
          capacity: g.capacity,
          total_servers: g.total_servers,
          active_servers: g.active_servers,
          omitted,
          servers: shown,
        };
      });
    } else {
      const ranked = [...filtered].sort(
        (a, b) =>
          b.player_count - a.player_count ||
          b.official - a.official ||
          a.name.toLowerCase().localeCompare(b.name.toLowerCase()),
      );
      const allowed = new Set(
        ranked.slice(0, opts.limit).map((s) => s.server_id),
      );
      groups = groupsRaw.map((g) => {
        const shown = g.items.filter((s) => allowed.has(s.server_id));
        const omitted = g.items.length - shown.length;
        omittedTotal += omitted;
        return {
          region_code: g.region_code,
          region_name: g.region_name,
          players: g.players,
          capacity: g.capacity,
          total_servers: g.total_servers,
          active_servers: g.active_servers,
          omitted,
          servers: shown,
        };
      });
    }
  } else {
    groups = groupsRaw.map((g) => ({
      region_code: g.region_code,
      region_name: g.region_name,
      players: g.players,
      capacity: g.capacity,
      total_servers: g.total_servers,
      active_servers: g.active_servers,
      omitted: 0,
      servers: g.items,
    }));
  }

  return {
    has_data: true,
    summary: {
      snapshot_id: latest.id,
      fetched_ts: latest.fetched_ts,
      fetched_at: latest.fetched_at,
      total_players: latest.total_players,
      total_capacity: latest.total_capacity,
      total_servers: latest.total_servers,
      active_servers: latest.active_servers,
      delta_players: prev ? latest.total_players - prev.total_players : null,
      snapshot_count: countRow?.cnt ?? 0,
      range_peak: rangePeak ?? null,
      all_time_peak: allTimePeak ?? null,
    },
    history: {
      points: sampledRows.map((r) => ({
        ts: r.fetched_ts,
        at: r.fetched_at,
        players: r.total_players,
        capacity: r.total_capacity,
        servers: r.total_servers,
        active_servers: r.active_servers,
      })),
      regions: regionSeries,
    },
    regions: latestRegionsRes.results ?? [],
    modes: modesRes.results ?? [],
    maps: mapsRes.results ?? [],
    groups,
    filtered_server_count: filtered.length,
    omitted_total: omittedTotal,
  };
}

export async function queryServerHistory(
  db: D1Database,
  serverId: string,
  rangeKey: string,
) {
  const seconds =
    rangeKey in RANGE_SECONDS
      ? RANGE_SECONDS[rangeKey]
      : RANGE_SECONDS["24h"];
  const cutoffTs = seconds !== null ? Date.now() / 1000 - seconds : 0;

  const res = await db
    .prepare(
      `SELECT s.fetched_ts, s.fetched_at, ss.name, ss.creator, ss.region_code,
              ss.player_count, ss.max_player_count, ss.mode, ss.map,
              ss.official, ss.requires_password, ss.mod_count
       FROM server_snapshots ss
       JOIN snapshots s ON s.id = ss.snapshot_id
       WHERE ss.server_id = ? AND s.fetched_ts >= ?
       ORDER BY s.fetched_ts ASC`,
    )
    .bind(serverId, cutoffTs)
    .all<{
      fetched_ts: number;
      fetched_at: string;
      name: string;
      creator: string;
      region_code: string;
      player_count: number;
      max_player_count: number;
      mode: string;
      map: string;
      official: number;
      requires_password: number;
      mod_count: number;
    }>();

  const rows = res.results ?? [];
  if (rows.length === 0) {
    return { found: false, server_id: serverId, points: [] };
  }

  const sampled = downsampleIndices(rows.length, 300).map((i) => rows[i]);
  const latest = rows[rows.length - 1];
  const peak = rows.reduce((best, r) =>
    r.player_count > best.player_count ? r : best,
  );

  return {
    found: true,
    server_id: serverId,
    name: latest.name,
    creator: latest.creator,
    region_code: latest.region_code,
    region_name:
      REGION_DISPLAY_NAMES[latest.region_code] ?? latest.region_code,
    current_players: latest.player_count,
    max_players: latest.max_player_count,
    mode: latest.mode,
    map: latest.map,
    official: Boolean(latest.official),
    requires_password: Boolean(latest.requires_password),
    mod_count: Number(latest.mod_count),
    join_url: buildJoinUrl(serverId),
    force_join_url: buildJoinUrl(serverId, true),
    peak_players: peak.player_count,
    peak_at: peak.fetched_at,
    points: sampled.map((r) => ({
      ts: r.fetched_ts,
      at: r.fetched_at,
      players: r.player_count,
      max_players: r.max_player_count,
      mode: r.mode,
      map: r.map,
    })),
  };
}
