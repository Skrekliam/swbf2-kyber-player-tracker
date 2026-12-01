/**
 * Cloudflare Worker entrypoint: HTTP API + Cron-triggered Kyber poller + D1.
 */

import {
  renderPlayersBadge,
  renderRegionBadge,
  renderSummaryCard,
} from "./badges";
import { pruneOldSnapshots, queryOverview, queryServerHistory, saveSnapshot } from "./db";
import { fetchServers } from "./kyber";

type AppEnv = Env & {
  REFRESH_TOKEN?: string;
};

const MANUAL_REFRESH_COOLDOWN_MS = 15_000;
let lastRefreshAtMs = 0;

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    },
  });
}

function svgResponse(svg: string): Response {
  return new Response(svg, {
    status: 200,
    headers: {
      "content-type": "image/svg+xml; charset=utf-8",
      "cache-control": "public, max-age=60, s-maxage=60",
    },
  });
}

function timingSafeEqual(a: string, b: string): boolean {
  const enc = new TextEncoder();
  const ab = enc.encode(a);
  const bb = enc.encode(b);
  if (ab.byteLength !== bb.byteLength) return false;
  let diff = 0;
  for (let i = 0; i < ab.byteLength; i++) {
    diff |= ab[i] ^ bb[i];
  }
  return diff === 0;
}

async function runPoll(env: AppEnv): Promise<{
  ok: boolean;
  snapshot_id?: number;
  total_players?: number;
  total_servers?: number;
  error?: string;
}> {
  const baseUrl = env.KYBER_BASE_URL || "https://api-rpc.prod.kyber.gg";
  const retentionDays = Number(env.RETENTION_DAYS ?? "30") || 0;

  try {
    const servers = await fetchServers(baseUrl);
    const snapshotId = await saveSnapshot(env.DB, servers);
    if (retentionDays > 0) {
      await pruneOldSnapshots(env.DB, retentionDays);
    }
    const totalPlayers = servers.reduce((sum, s) => sum + s.playerCount, 0);
    console.log(
      JSON.stringify({
        event: "kyber_poll_saved",
        snapshot_id: snapshotId,
        total_players: totalPlayers,
        total_servers: servers.length,
      }),
    );
    return {
      ok: true,
      snapshot_id: snapshotId,
      total_players: totalPlayers,
      total_servers: servers.length,
    };
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    console.error(JSON.stringify({ event: "kyber_poll_failed", error: message }));
    return {
      ok: false,
      error: message,
    };
  }
}

export default {
  async fetch(request: Request, env: AppEnv): Promise<Response> {
    const url = new URL(request.url);
    const path = url.pathname;

    if (path === "/api/overview" && request.method === "GET") {
      const intervalMinutes = Number(env.INTERVAL_MINUTES ?? "5") || 5;
      const defaultLimit = Math.max(0, Number(env.DEFAULT_LIMIT ?? "50") || 0);
      const defaultPerRegion = String(env.DEFAULT_PER_REGION ?? "0") === "1";

      const rangeKey = url.searchParams.get("range") ?? "24h";
      const limitParam = url.searchParams.get("limit");
      const limit =
        limitParam !== null && !Number.isNaN(Number(limitParam))
          ? Math.max(0, Math.floor(Number(limitParam)))
          : defaultLimit;
      const perRegionParam = url.searchParams.get("per_region");
      const perRegion =
        perRegionParam !== null
          ? perRegionParam === "1" || perRegionParam === "true"
          : defaultPerRegion;
      const minPlayers = Math.max(
        0,
        Math.floor(Number(url.searchParams.get("min_players") ?? "0") || 0),
      );
      const regionFilter = url.searchParams.get("region") ?? "";
      const search = url.searchParams.get("search") ?? "";

      const data = await queryOverview(env.DB, {
        rangeKey,
        limit,
        perRegion,
        minPlayers,
        regionFilter,
        search,
      });

      const nextFetchTs = data.summary
        ? data.summary.fetched_ts + intervalMinutes * 60
        : null;

      return jsonResponse({
        ...data,
        poller: {
          interval_minutes: intervalMinutes,
          next_fetch_ts: nextFetchTs,
          is_fetching: false,
          last_error: null,
          base_url: env.KYBER_BASE_URL || "https://api-rpc.prod.kyber.gg",
          default_limit: defaultLimit,
          default_per_region: defaultPerRegion,
          mode: "cloudflare-d1",
        },
      });
    }

    const serverMatch = path.match(/^\/api\/server\/([^/]+)\/history$/);
    if (serverMatch && request.method === "GET") {
      const serverId = decodeURIComponent(serverMatch[1]);
      const rangeKey = url.searchParams.get("range") ?? "24h";
      const history = await queryServerHistory(env.DB, serverId, rangeKey);
      return jsonResponse(history);
    }

    if (path === "/api/refresh" && request.method === "POST") {
      if (env.REFRESH_TOKEN) {
        const auth = request.headers.get("authorization") ?? "";
        if (!timingSafeEqual(auth, `Bearer ${env.REFRESH_TOKEN}`)) {
          return jsonResponse({ ok: false, error: "Unauthorized" }, 401);
        }
      }

      const nowMs = Date.now();
      if (nowMs - lastRefreshAtMs < MANUAL_REFRESH_COOLDOWN_MS) {
        return jsonResponse(
          {
            ok: false,
            error: "Please wait a few seconds between manual refreshes.",
          },
          429,
        );
      }
      lastRefreshAtMs = nowMs;

      const result = await runPoll(env);
      return jsonResponse(result, result.ok ? 200 : 502);
    }

    if (path === "/api/health" && request.method === "GET") {
      return jsonResponse({ status: "ok", runtime: "cloudflare-worker-d1" });
    }

    if (request.method === "GET" && (path === "/badge/players.svg" || path === "/badge/summary.svg")) {
      const data = await queryOverview(env.DB, {
        rangeKey: "1h",
        limit: 0,
        perRegion: false,
        minPlayers: 0,
        regionFilter: "",
        search: "",
      });
      const svg =
        path === "/badge/summary.svg"
          ? renderSummaryCard(data)
          : renderPlayersBadge(data);
      return svgResponse(svg);
    }

    const regionBadgeMatch = path.match(/^\/badge\/region\/([A-Za-z0-9_-]+)\.svg$/);
    if (regionBadgeMatch && request.method === "GET") {
      const data = await queryOverview(env.DB, {
        rangeKey: "1h",
        limit: 0,
        perRegion: false,
        minPlayers: 0,
        regionFilter: "",
        search: "",
      });
      return svgResponse(renderRegionBadge(data, regionBadgeMatch[1]));
    }

    if ((path === "/" || path === "/index.html") && (request.method === "GET" || request.method === "HEAD")) {
      const assetRes = await env.ASSETS.fetch(request);
      if (!assetRes.ok) {
        return assetRes;
      }

      try {
        const data = await queryOverview(env.DB, {
          rangeKey: "1h",
          limit: 0,
          perRegion: false,
          minPlayers: 0,
          regionFilter: "",
          search: "",
        });
        if (data.has_data && data.summary) {
          const s = data.summary;
          const regionsText = data.regions
            .map((r) => `${r.region_code}: ${r.players}p (${r.servers} srv)`)
            .join(" • ");
          const ogTitle = `KYBER — ${s.total_players} Players Online • ${s.active_servers}/${s.total_servers} SWBF2 Servers`;
          const ogDesc = regionsText
            ? `${regionsText} — Live Star Wars Battlefront II regional server browser & kl:// launcher deep links.`
            : `Live Star Wars Battlefront II KYBER server tracker (${s.total_players} online across ${s.total_servers} servers).`;

          const rewritten = new HTMLRewriter()
            .on('meta[property="og:title"]', {
              element(el) {
                el.setAttribute("content", ogTitle);
              },
            })
            .on('meta[property="og:description"]', {
              element(el) {
                el.setAttribute("content", ogDesc);
              },
            })
            .on('meta[name="twitter:title"]', {
              element(el) {
                el.setAttribute("content", ogTitle);
              },
            })
            .on('meta[name="twitter:description"]', {
              element(el) {
                el.setAttribute("content", ogDesc);
              },
            })
            .on('meta[name="description"]', {
              element(el) {
                el.setAttribute("content", ogDesc);
              },
            })
            .transform(assetRes);

          const headers = new Headers(rewritten.headers);
          headers.set("cache-control", "public, max-age=60");
          return new Response(rewritten.body, {
            status: rewritten.status,
            headers,
          });
        }
      } catch (err) {
        console.error(
          JSON.stringify({
            event: "og_rewrite_failed",
            error: err instanceof Error ? err.message : String(err),
          }),
        );
      }
      return assetRes;
    }

    return env.ASSETS.fetch(request);
  },

  async scheduled(
    _controller: ScheduledController,
    env: AppEnv,
    ctx: ExecutionContext,
  ): Promise<void> {
    ctx.waitUntil(runPoll(env));
  },
} satisfies ExportedHandler<AppEnv>;
