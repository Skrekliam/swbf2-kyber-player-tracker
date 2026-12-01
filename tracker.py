"""Kyber (Star Wars Battlefront II) CLI player & server tracker.

Queries the public Kyber gRPC ServerBrowser.GetServers endpoint over HTTP/2,
tracks total players online across refreshes, groups servers by region,
and displays up to a configurable server limit every N minutes.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from kyber_client import (
    DEFAULT_HOSTS,
    ServerInfo,
    apply_limit,
    fetch_servers,
    group_by_region,
    resolve_base_url,
)

try:
    from rich import box
    from rich.console import Console
    from rich.markup import escape as rich_escape
    from rich.panel import Panel
    from rich.table import Table

    HAS_RICH = True
except ImportError:
    HAS_RICH = False


def append_csv_log(
    csv_path: Path,
    timestamp: datetime,
    servers: list[ServerInfo],
    grouped: list[tuple[str, str, int, int, list[ServerInfo]]],
) -> None:
    file_exists = csv_path.exists() and csv_path.stat().st_size > 0
    region_totals = {code: players for code, _, players, _, _ in grouped}
    total_players = sum(s.player_count for s in servers)
    active_servers = sum(1 for s in servers if s.player_count > 0)

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(
                [
                    "timestamp",
                    "total_players",
                    "total_servers",
                    "active_servers",
                    "EU",
                    "NA",
                    "OC",
                    "SA",
                    "AS",
                    "AF",
                    "UNKNOWN",
                ]
            )
        writer.writerow(
            [
                timestamp.isoformat(timespec="seconds"),
                total_players,
                len(servers),
                active_servers,
                region_totals.get("EU", 0),
                region_totals.get("NA", 0),
                region_totals.get("OC", 0),
                region_totals.get("SA", 0),
                region_totals.get("AS", 0),
                region_totals.get("AF", 0),
                region_totals.get("UNKNOWN", 0),
            ]
        )


def render_rich(
    console: "Console",
    timestamp: datetime,
    servers: list[ServerInfo],
    display_groups: list[tuple[str, str, int, int, list[ServerInfo], int]],
    omitted_total: int,
    prev_players: int | None,
    peak_players: int,
    peak_time: datetime,
    interval_minutes: float,
    limit: int,
    per_region: bool,
    once: bool,
) -> None:
    total_players = sum(s.player_count for s in servers)
    total_capacity = sum(s.max_player_count for s in servers)
    active_servers = sum(1 for s in servers if s.player_count > 0)

    delta_str = ""
    if prev_players is not None:
        diff = total_players - prev_players
        if diff > 0:
            delta_str = f" [green](+{diff})[/green]"
        elif diff < 0:
            delta_str = f" [red]({diff})[/red]"
        else:
            delta_str = " [dim](0)[/dim]"

    region_summary = "  |  ".join(
        f"[bold]{code}[/bold]: {players} players ({len(items)} srv)"
        for code, _, players, _, items in group_by_region(servers)
    )

    next_note = (
        "Single run (--once)"
        if once
        else f"Refreshing every {interval_minutes:g} min  (Ctrl+C to stop)"
    )
    if limit > 0:
        scope = "per region" if per_region else "total"
        limit_note = f"Top {limit} servers ({scope}) shown"
    else:
        limit_note = "Showing all servers"

    header_text = (
        f"[bold cyan]Players Online:[/bold cyan] [bold white]{total_players}[/bold white]{delta_str}"
        f" / {total_capacity} slots    "
        f"[bold cyan]Servers:[/bold cyan] {len(servers)} ({active_servers} populated)    "
        f"[bold cyan]Session Peak:[/bold cyan] {peak_players} ({peak_time.strftime('%H:%M:%S')})\n"
        f"[bold cyan]Regions:[/bold cyan] {region_summary or 'None'}\n"
        f"[dim]Updated {timestamp.strftime('%Y-%m-%d %H:%M:%S')}  •  {limit_note}  •  {next_note}[/dim]"
    )

    console.print(
        Panel(
            header_text,
            title="[bold yellow]KYBER — Star Wars Battlefront II Server Tracker[/bold yellow]",
            border_style="bright_blue",
        )
    )

    for code, label, players, capacity, shown, omitted in display_groups:
        if not shown and omitted == 0:
            continue

        table = Table(
            title=f"{label} — {players}/{capacity} players online ({len(shown) + omitted} servers)",
            box=box.ROUNDED,
            show_lines=False,
            expand=True,
            title_style="bold magenta",
        )
        table.add_column("Server", style="bold white", ratio=3, no_wrap=True)
        table.add_column("Players", justify="right", style="cyan", width=9)
        table.add_column("Mode", style="green", ratio=2, no_wrap=True)
        table.add_column("Map", style="yellow", ratio=2, no_wrap=True)
        table.add_column("Tags", style="dim", width=16, no_wrap=True)

        if not shown:
            table.add_row("[dim](truncated by --limit)[/dim]", "-", "-", "-", "-")
        else:
            for srv in shown:
                tags = []
                if srv.official:
                    tags.append("Official")
                if srv.requires_password:
                    tags.append("Locked")
                if srv.mod_count:
                    mod_label = "mod" if srv.mod_count == 1 else "mods"
                    tags.append(f"{srv.mod_count} {mod_label}")

                p_style = "bold green" if srv.player_count > 0 else "dim"
                safe_name = rich_escape(srv.name)
                linked_name = (
                    f"[link={srv.join_url}]{safe_name}[/link]"
                    if srv.id
                    else safe_name
                )
                table.add_row(
                    linked_name,
                    f"[{p_style}]{srv.player_count}/{srv.max_player_count}[/{p_style}]",
                    srv.display_mode,
                    srv.display_map,
                    ", ".join(tags) if tags else "Vanilla",
                )

        console.print(table)
        if omitted > 0:
            console.print(f"[dim]  ... and {omitted} more server(s) in {code}[/dim]")

    if omitted_total > 0:
        console.print(
            f"\n[dim]Total hidden by limit: {omitted_total} server(s). "
            "Use --limit 0 to show all servers.[/dim]"
        )


def render_plain(
    timestamp: datetime,
    servers: list[ServerInfo],
    display_groups: list[tuple[str, str, int, int, list[ServerInfo], int]],
    omitted_total: int,
    prev_players: int | None,
    peak_players: int,
    peak_time: datetime,
) -> None:
    total_players = sum(s.player_count for s in servers)
    active_servers = sum(1 for s in servers if s.player_count > 0)
    delta = ""
    if prev_players is not None:
        diff = total_players - prev_players
        delta = f" ({diff:+d})" if diff != 0 else " (0)"

    print("=" * 80)
    print(
        f"KYBER Tracker @ {timestamp.strftime('%Y-%m-%d %H:%M:%S')} | "
        f"Players Online: {total_players}{delta} | "
        f"Servers: {len(servers)} ({active_servers} populated) | "
        f"Peak: {peak_players} @ {peak_time.strftime('%H:%M:%S')}"
    )
    print("=" * 80)

    for code, label, players, capacity, shown, omitted in display_groups:
        print(f"\n[{label}] {players}/{capacity} players ({len(shown) + omitted} servers)")
        print("-" * 80)
        for srv in shown:
            flags = []
            if srv.official:
                flags.append("Official")
            if srv.requires_password:
                flags.append("Locked")
            if srv.mod_count:
                mod_label = "mod" if srv.mod_count == 1 else "mods"
                flags.append(f"{srv.mod_count} {mod_label}")
            tag_str = f" [{', '.join(flags)}]" if flags else ""
            print(
                f"  {srv.player_count:>2}/{srv.max_player_count:<2} | "
                f"{srv.name[:34]:<34} | {srv.display_mode[:20]:<20} | {srv.display_map}{tag_str}"
            )
        if omitted > 0:
            print(f"  ... and {omitted} more server(s) in {code}")

    if omitted_total > 0:
        print(f"\n({omitted_total} server(s) hidden by --limit; pass --limit 0 to show all)")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Track Star Wars Battlefront II (Kyber) online players and servers by region."
    )
    parser.add_argument(
        "-n",
        "--interval",
        type=float,
        default=5.0,
        help="Fetch interval in minutes (default: 5).",
    )
    parser.add_argument(
        "-l",
        "--limit",
        type=int,
        default=0,
        help="Maximum number of servers to list (0 = no limit, default: 0).",
    )
    parser.add_argument(
        "--per-region",
        action="store_true",
        help="Apply --limit to each region individually instead of globally.",
    )
    parser.add_argument(
        "--min-players",
        type=int,
        default=0,
        help="Only include servers with at least this many players (default: 0).",
    )
    parser.add_argument(
        "--region",
        type=str,
        default="",
        help="Filter by region code (e.g. EU, NA, OC, SA, AS, AF).",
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
        help="Override full base URL (e.g. https://api-rpc.prod.kyber.gg).",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
        help="Optional CSV file path to append player-count snapshots.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Fetch once and exit without looping.",
    )
    parser.add_argument(
        "--no-clear",
        action="store_true",
        help="Do not clear the terminal between fetches.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.interval <= 0 and not args.once:
        print("Error: --interval must be greater than 0.", file=sys.stderr)
        return 2
    if args.limit < 0:
        print("Error: --limit must be >= 0.", file=sys.stderr)
        return 2

    base_url = resolve_base_url(args.env, args.url)
    console = Console() if HAS_RICH else None
    prev_players: int | None = None
    peak_players = -1
    peak_time = datetime.now()
    region_filter = args.region.strip().upper()

    try:
        while True:
            now = datetime.now()
            try:
                servers = fetch_servers(base_url)
                if region_filter:
                    servers = [s for s in servers if s.region_code == region_filter]
                if args.min_players > 0:
                    servers = [s for s in servers if s.player_count >= args.min_players]

                total_players = sum(s.player_count for s in servers)
                if total_players > peak_players:
                    peak_players = total_players
                    peak_time = now

                grouped = group_by_region(servers)
                display_groups, omitted_total = apply_limit(
                    grouped, args.limit, args.per_region
                )

                if args.csv is not None:
                    append_csv_log(args.csv, now, servers, grouped)

                if not args.once and not args.no_clear:
                    if console:
                        console.clear()
                    else:
                        os.system("cls" if os.name == "nt" else "clear")

                if console:
                    render_rich(
                        console=console,
                        timestamp=now,
                        servers=servers,
                        display_groups=display_groups,
                        omitted_total=omitted_total,
                        prev_players=prev_players,
                        peak_players=peak_players,
                        peak_time=peak_time,
                        interval_minutes=args.interval,
                        limit=args.limit,
                        per_region=args.per_region,
                        once=args.once,
                    )
                else:
                    render_plain(
                        timestamp=now,
                        servers=servers,
                        display_groups=display_groups,
                        omitted_total=omitted_total,
                        prev_players=prev_players,
                        peak_players=peak_players,
                        peak_time=peak_time,
                    )

                prev_players = total_players
            except Exception as exc:
                msg = f"[{now.strftime('%H:%M:%S')}] Failed to fetch servers: {exc}"
                if console:
                    console.print(f"[bold red]{msg}[/bold red]")
                else:
                    print(msg, file=sys.stderr)

            if args.once:
                break

            time.sleep(args.interval * 60.0)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
