"""Zero-dependency SVG badge & summary card generators for Flask server."""

from __future__ import annotations

from html import escape
from typing import Any

from kyber_client import REGION_DISPLAY_NAMES

REGION_BADGE_COLORS = {
    "EU": "#0284c7",
    "NA": "#d97706",
    "OC": "#059669",
    "SA": "#7c3aed",
    "AS": "#ea580c",
    "AF": "#db2777",
    "UNKNOWN": "#475569",
}

FONT_STACK = "Verdana,Geneva,DejaVu Sans,sans-serif"
CARD_FONT = "-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif"


def _approx_text_width(text: str, px_per_char: float = 6.6) -> int:
    return max(24, int(-(-len(text) * px_per_char // 1)))


def render_pill_badge(label: str, value: str, color: str = "#0284c7") -> str:
    safe_label = escape(label)
    safe_value = escape(value)
    left_w = _approx_text_width(label) + 16
    right_w = _approx_text_width(value) + 16
    total_w = left_w + right_w
    left_cx = f"{left_w / 2:.1f}"
    right_cx = f"{left_w + right_w / 2:.1f}"

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="22" '
        f'role="img" aria-label="{safe_label}: {safe_value}">\n'
        f"  <title>{safe_label}: {safe_value}</title>\n"
        '  <linearGradient id="s" x2="0" y2="100%">\n'
        '    <stop offset="0" stop-color="#bbb" stop-opacity=".12"/>\n'
        '    <stop offset="1" stop-opacity=".15"/>\n'
        "  </linearGradient>\n"
        '  <clipPath id="r">\n'
        f'    <rect width="{total_w}" height="22" rx="4" fill="#fff"/>\n'
        "  </clipPath>\n"
        '  <g clip-path="url(#r)">\n'
        f'    <rect width="{left_w}" height="22" fill="#1e293b"/>\n'
        f'    <rect x="{left_w}" width="{right_w}" height="22" fill="{escape(color)}"/>\n'
        f'    <rect width="{total_w}" height="22" fill="url(#s)"/>\n'
        "  </g>\n"
        f'  <g fill="#fff" text-anchor="middle" font-family="{FONT_STACK}" '
        'text-rendering="geometricPrecision" font-size="11">\n'
        f'    <text x="{left_cx}" y="15" fill="#010101" fill-opacity=".35">{safe_label}</text>\n'
        f'    <text x="{left_cx}" y="14" fill="#e2e8f0">{safe_label}</text>\n'
        f'    <text x="{right_cx}" y="15" fill="#010101" fill-opacity=".35">{safe_value}</text>\n'
        f'    <text x="{right_cx}" y="14" fill="#ffffff" font-weight="bold">{safe_value}</text>\n'
        "  </g>\n"
        "</svg>"
    )


def render_players_badge(data: dict[str, Any]) -> str:
    if not data.get("has_data") or not data.get("summary"):
        return render_pill_badge("KYBER Players", "awaiting data", "#475569")
    s = data["summary"]
    color = "#059669" if s["total_players"] > 0 else "#475569"
    return render_pill_badge(
        "KYBER Online",
        f"{s['total_players']} players • {s['active_servers']}/{s['total_servers']} srv",
        color,
    )


def render_region_badge(data: dict[str, Any], region_code: str) -> str:
    code = region_code.strip().upper()
    display_name = REGION_DISPLAY_NAMES.get(code, code)
    color = REGION_BADGE_COLORS.get(code, "#475569")

    if not data.get("has_data"):
        return render_pill_badge(f"{display_name} ({code})", "no data", "#475569")

    found = next((r for r in data.get("regions", []) if r["region_code"] == code), None)
    players = found["players"] if found else 0
    servers = found["servers"] if found else 0
    unit = "player" if players == 1 else "players"
    return render_pill_badge(
        f"{display_name} ({code})",
        f"{players} {unit} • {servers} srv",
        color if players > 0 else "#475569",
    )


def render_summary_card(data: dict[str, Any]) -> str:
    width = 540
    if not data.get("has_data") or not data.get("summary"):
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="120" '
            f'viewBox="0 0 {width} 120">\n'
            f'  <rect width="{width}" height="120" rx="12" fill="#0f172a" stroke="#1e293b"/>\n'
            f'  <text x="24" y="52" fill="#f8fafc" font-family="{CARD_FONT}" '
            'font-size="16" font-weight="700">KYBER — Star Wars Battlefront II Live Tracker</text>\n'
            f'  <text x="24" y="80" fill="#94a3b8" font-family="{CARD_FONT}" '
            'font-size="13">Waiting for initial server snapshot...</text>\n'
            "</svg>"
        )

    s = data["summary"]
    regions = data.get("regions") or [
        {
            "region_code": "NONE",
            "region_name": "No Active Regions",
            "players": 0,
            "capacity": 0,
            "servers": 0,
            "active_servers": 0,
        }
    ]

    row_h = 32
    header_h = 104
    footer_h = 24
    height = header_h + len(regions) * row_h + footer_h

    delta = s.get("delta_players")
    delta_str = ""
    if delta is not None:
        delta_str = f" (+{delta})" if delta > 0 else (f" ({delta})" if delta < 0 else " (0)")

    util_pct = (
        f"{(s['total_players'] / s['total_capacity']) * 100:.1f}"
        if s["total_capacity"]
        else "0.0"
    )
    max_players = max(1, *(r["players"] for r in regions))
    bar_x = 190
    bar_w = 205

    rows_svg = []
    for idx, r in enumerate(regions):
        y = header_h + idx * row_h
        color = REGION_BADGE_COLORS.get(r["region_code"], "#38bdf8")
        fill_w = max(6, round((r["players"] / max_players) * bar_w)) if r["players"] > 0 else 0
        label = escape(f"{r['region_name']} ({r['region_code']})")
        bar_rect = (
            f'<rect x="{bar_x}" y="6" width="{fill_w}" height="10" rx="5" fill="{escape(color)}"/>'
            if fill_w > 0
            else ""
        )
        rows_svg.append(
            f'  <g transform="translate(0, {y})">\n'
            f'    <text x="24" y="16" fill="#e2e8f0" font-family="{CARD_FONT}" font-size="12.5" font-weight="600">{label}</text>\n'
            f'    <rect x="{bar_x}" y="6" width="{bar_w}" height="10" rx="5" fill="#1e293b"/>\n'
            f"    {bar_rect}\n"
            f'    <text x="{width - 24}" y="16" text-anchor="end" fill="#cbd5e1" font-family="{CARD_FONT}" font-size="12" font-weight="600">{r["players"]}p • {r["active_servers"]}/{r["servers"]} srv</text>\n'
            "  </g>"
        )

    updated = escape(s["fetched_at"].replace("T", " ").replace("+00:00", " UTC").replace("Z", " UTC"))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="KYBER Star Wars Battlefront II Live Player Count">\n'
        f'  <rect width="{width}" height="{height}" rx="12" fill="#0b1120" stroke="#1e293b" stroke-width="1.5"/>\n'
        f'  <text x="24" y="34" fill="#fbbf24" font-family="{CARD_FONT}" font-size="15" font-weight="700">KYBER — Star Wars Battlefront II Live Status</text>\n'
        f'  <rect x="{width - 78}" y="18" width="54" height="22" rx="11" fill="#064e3b" stroke="#10b981" stroke-opacity=".5"/>\n'
        f'  <circle cx="{width - 63}" cy="29" r="3.5" fill="#34d399"/>\n'
        f'  <text x="{width - 42}" y="33" text-anchor="middle" fill="#6ee7b7" font-family="{CARD_FONT}" font-size="10.5" font-weight="700">LIVE</text>\n'
        f'  <text x="24" y="66" fill="#38bdf8" font-family="{CARD_FONT}" font-size="22" font-weight="700">{s["total_players"]} online{escape(delta_str)}</text>\n'
        f'  <text x="24" y="85" fill="#94a3b8" font-family="{CARD_FONT}" font-size="12">{s["active_servers"]}/{s["total_servers"]} populated servers  •  {util_pct}% of {s["total_capacity"]} slots</text>\n'
        f'  <line x1="24" y1="96" x2="{width - 24}" y2="96" stroke="#1e293b" stroke-width="1"/>\n'
        + "\n".join(rows_svg)
        + f'\n  <text x="24" y="{height - 10}" fill="#64748b" font-family="{CARD_FONT}" font-size="10.5">Updated {updated}</text>\n'
        "</svg>"
    )
