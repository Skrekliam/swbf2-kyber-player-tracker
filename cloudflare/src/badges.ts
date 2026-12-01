/**
 * Zero-dependency SVG badge & live summary card generator for README embeds.
 * Compatible with GitHub's camo.githubusercontent.com image proxy.
 */

import { REGION_DISPLAY_NAMES } from "./kyber";

const REGION_BADGE_COLORS: Record<string, string> = {
  EU: "#0284c7",
  NA: "#d97706",
  OC: "#059669",
  SA: "#7c3aed",
  AS: "#ea580c",
  AF: "#db2777",
  UNKNOWN: "#475569",
};

const FONT_STACK =
  "Verdana,Geneva,DejaVu Sans,sans-serif";
const CARD_FONT =
  "-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif";

function escapeXml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

function approxTextWidth(text: string, pxPerChar = 6.6): number {
  return Math.max(24, Math.ceil(text.length * pxPerChar));
}

export function renderPillBadge(
  label: string,
  value: string,
  color = "#0284c7",
): string {
  const safeLabel = escapeXml(label);
  const safeValue = escapeXml(value);
  const leftWidth = approxTextWidth(label) + 16;
  const rightWidth = approxTextWidth(value) + 16;
  const totalWidth = leftWidth + rightWidth;
  const leftCenter = (leftWidth / 2).toFixed(1);
  const rightCenter = (leftWidth + rightWidth / 2).toFixed(1);

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${totalWidth}" height="22" role="img" aria-label="${safeLabel}: ${safeValue}">
  <title>${safeLabel}: ${safeValue}</title>
  <linearGradient id="s" x2="0" y2="100%">
    <stop offset="0" stop-color="#bbb" stop-opacity=".12"/>
    <stop offset="1" stop-opacity=".15"/>
  </linearGradient>
  <clipPath id="r">
    <rect width="${totalWidth}" height="22" rx="4" fill="#fff"/>
  </clipPath>
  <g clip-path="url(#r)">
    <rect width="${leftWidth}" height="22" fill="#1e293b"/>
    <rect x="${leftWidth}" width="${rightWidth}" height="22" fill="${escapeXml(color)}"/>
    <rect width="${totalWidth}" height="22" fill="url(#s)"/>
  </g>
  <g fill="#fff" text-anchor="middle" font-family="${FONT_STACK}" text-rendering="geometricPrecision" font-size="11">
    <text x="${leftCenter}" y="15" fill="#010101" fill-opacity=".35">${safeLabel}</text>
    <text x="${leftCenter}" y="14" fill="#e2e8f0">${safeLabel}</text>
    <text x="${rightCenter}" y="15" fill="#010101" fill-opacity=".35">${safeValue}</text>
    <text x="${rightCenter}" y="14" fill="#ffffff" font-weight="bold">${safeValue}</text>
  </g>
</svg>`;
}

export interface BadgeRegionItem {
  region_code: string;
  region_name: string;
  players: number;
  capacity: number;
  servers: number;
  active_servers: number;
}

export interface BadgeOverviewData {
  has_data: boolean;
  summary: {
    fetched_at: string;
    total_players: number;
    total_capacity: number;
    total_servers: number;
    active_servers: number;
    delta_players: number | null;
  } | null;
  regions: BadgeRegionItem[];
}

export function renderPlayersBadge(data: BadgeOverviewData): string {
  if (!data.has_data || !data.summary) {
    return renderPillBadge("KYBER Players", "awaiting data", "#475569");
  }
  const { total_players, active_servers, total_servers } = data.summary;
  const color = total_players > 0 ? "#059669" : "#475569";
  return renderPillBadge(
    "KYBER Online",
    `${total_players} players • ${active_servers}/${total_servers} srv`,
    color,
  );
}

export function renderRegionBadge(
  data: BadgeOverviewData,
  regionCode: string,
): string {
  const code = regionCode.trim().toUpperCase();
  const displayName = REGION_DISPLAY_NAMES[code] ?? code;
  const color = REGION_BADGE_COLORS[code] ?? "#475569";

  if (!data.has_data) {
    return renderPillBadge(`${displayName} (${code})`, "no data", "#475569");
  }

  const found = data.regions.find((r) => r.region_code === code);
  const players = found ? found.players : 0;
  const servers = found ? found.servers : 0;
  const unit = players === 1 ? "player" : "players";
  return renderPillBadge(
    `${displayName} (${code})`,
    `${players} ${unit} • ${servers} srv`,
    players > 0 ? color : "#475569",
  );
}

export function renderSummaryCard(data: BadgeOverviewData): string {
  const width = 540;
  if (!data.has_data || !data.summary) {
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="120" viewBox="0 0 ${width} 120">
  <rect width="${width}" height="120" rx="12" fill="#0f172a" stroke="#1e293b"/>
  <text x="24" y="52" fill="#f8fafc" font-family="${CARD_FONT}" font-size="16" font-weight="700">KYBER — Star Wars Battlefront II Live Tracker</text>
  <text x="24" y="80" fill="#94a3b8" font-family="${CARD_FONT}" font-size="13">Waiting for initial server snapshot...</text>
</svg>`;
  }

  const s = data.summary;
  const regions = data.regions.length
    ? data.regions
    : [
        {
          region_code: "NONE",
          region_name: "No Active Regions",
          players: 0,
          capacity: 0,
          servers: 0,
          active_servers: 0,
        },
      ];

  const rowHeight = 32;
  const headerHeight = 104;
  const footerHeight = 24;
  const height = headerHeight + regions.length * rowHeight + footerHeight;

  const deltaStr =
    s.delta_players === null
      ? ""
      : s.delta_players > 0
        ? ` (+${s.delta_players})`
        : s.delta_players < 0
          ? ` (${s.delta_players})`
          : " (0)";
  const utilPct = s.total_capacity
    ? ((s.total_players / s.total_capacity) * 100).toFixed(1)
    : "0.0";
  const maxPlayers = Math.max(1, ...regions.map((r) => r.players));
  const barX = 190;
  const barWidth = 205;

  const regionRows = regions
    .map((r, idx) => {
      const y = headerHeight + idx * rowHeight;
      const color = REGION_BADGE_COLORS[r.region_code] ?? "#38bdf8";
      const fillW =
        r.players > 0
          ? Math.max(6, Math.round((r.players / maxPlayers) * barWidth))
          : 0;
      const label = `${r.region_name} (${r.region_code})`;
      return `
  <g transform="translate(0, ${y})">
    <text x="24" y="16" fill="#e2e8f0" font-family="${CARD_FONT}" font-size="12.5" font-weight="600">${escapeXml(label)}</text>
    <rect x="${barX}" y="6" width="${barWidth}" height="10" rx="5" fill="#1e293b"/>
    ${fillW > 0 ? `<rect x="${barX}" y="6" width="${fillW}" height="10" rx="5" fill="${escapeXml(color)}"/>` : ""}
    <text x="${width - 24}" y="16" text-anchor="end" fill="#cbd5e1" font-family="${CARD_FONT}" font-size="12" font-weight="600">${r.players}p • ${r.active_servers}/${r.servers} srv</text>
  </g>`;
    })
    .join("");

  const updatedLabel = escapeXml(s.fetched_at.replace("T", " ").replace("Z", " UTC"));

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="KYBER Star Wars Battlefront II Live Player Count">
  <rect width="${width}" height="${height}" rx="12" fill="#0b1120" stroke="#1e293b" stroke-width="1.5"/>
  <text x="24" y="34" fill="#fbbf24" font-family="${CARD_FONT}" font-size="15" font-weight="700">KYBER — Star Wars Battlefront II Live Status</text>
  <rect x="${width - 78}" y="18" width="54" height="22" rx="11" fill="#064e3b" stroke="#10b981" stroke-opacity=".5"/>
  <circle cx="${width - 63}" cy="29" r="3.5" fill="#34d399"/>
  <text x="${width - 42}" y="33" text-anchor="middle" fill="#6ee7b7" font-family="${CARD_FONT}" font-size="10.5" font-weight="700">LIVE</text>

  <text x="24" y="66" fill="#38bdf8" font-family="${CARD_FONT}" font-size="22" font-weight="700">${s.total_players} online${escapeXml(deltaStr)}</text>
  <text x="24" y="85" fill="#94a3b8" font-family="${CARD_FONT}" font-size="12">${s.active_servers}/${s.total_servers} populated servers  •  ${utilPct}% of ${s.total_capacity} slots</text>
  <line x1="24" y1="96" x2="${width - 24}" y2="96" stroke="#1e293b" stroke-width="1"/>
  ${regionRows}
  <text x="24" y="${height - 10}" fill="#64748b" font-family="${CARD_FONT}" font-size="10.5">Updated ${updatedLabel}</text>
</svg>`;
}
