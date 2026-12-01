"""Kyber gRPC ServerBrowser client and protobuf wire decoder."""

from __future__ import annotations

import gzip
import struct
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx

DEFAULT_HOSTS = {
    "prod": "api-rpc.prod.kyber.gg",
    "stage": "api-rpc.stage.kyber.gg",
    "local": "localhost:9027",
}

GRPC_GET_SERVERS_PATH = "/kyber_api.ServerBrowser/GetServers"

REGION_DISPLAY_NAMES = {
    "NA": "North America",
    "SA": "South America",
    "EU": "Europe",
    "AS": "Asia",
    "OC": "Oceania",
    "AF": "Africa",
    "UNKNOWN": "Unknown Region",
}

PROXY_REGIONS = {
    "us-ashburn": "NA",
    "us-chicago": "NA",
    "de-nuremberg": "EU",
    "au-sydney": "OC",
}

MAP_NAMES = {
    "S5_1/Levels/MP/Geonosis_01/Geonosis_01": "Geonosis",
    "S6_2/Geonosis_02/Levels/Geonosis_02/Geonosis_02": "Geonosis",
    "Levels/MP/Kamino_01/Kamino_01": "Kamino",
    "S7_1/Levels/Kamino_03/Kamino_03": "Kamino",
    "Levels/MP/Naboo_01/Naboo_01": "Naboo",
    "Levels/MP/Naboo_02/Naboo_02": "Naboo",
    "S7_2/Levels/Naboo_03/Naboo_03": "Naboo",
    "Levels/MP/Kashyyyk_01/Kashyyyk_01": "Kashyyyk",
    "S7/Levels/Kashyyyk_02/Kashyyyk_02": "Kashyyyk",
    "S8/Felucia/Levels/MP/Felucia_01/Felucia_01": "Felucia",
    "S3/Levels/Kessel_01/Kessel_01": "Kessel",
    "S9_3/Scarif/Levels/MP/Scarif_02/Scarif_02": "Scarif",
    "Levels/MP/Tatooine_01/Tatooine_01": "Tatooine",
    "S9_3/Tatooine_02/Tatooine_02": "Tatooine",
    "Levels/MP/Yavin_01/Yavin_01": "Yavin",
    "Levels/MP/Hoth_01/Hoth_01": "Hoth",
    "S9_3/Hoth_02/Hoth_02": "Hoth",
    "S2/Levels/CloudCity_01/CloudCity_01": "Bespin",
    "S2_2/Levels/JabbasPalace_01/JabbasPalace_01": "Tatooine - Jabba's Palace",
    "Levels/MP/Endor_01/Endor_01": "Endor",
    "S2_1/Levels/Endor_02/Endor_02": "Endor - Ewok Village",
    "S8_1/Endor_04/Endor_04": "Endor - Research Station 9",
    "Levels/MP/DeathStar02_01/DeathStar02_01": "Death Star II",
    "Levels/MP/Jakku_01/Jakku_01": "Jakku",
    "S9/Jakku_02/Jakku_02": "Jakku",
    "Levels/MP/Takodana_01/Takodana_01": "Takodana",
    "S9/Takodana_02/Takodana_02": "Takodana",
    "Levels/MP/StarKiller_01/StarKiller_01": "Starkiller Base",
    "S9/StarKiller_02/StarKiller_02": "Starkiller Base",
    "S1/Levels/Crait_01/Crait_01": "Crait",
    "S9_3/Crait/Crait_02": "Crait",
    "S9/Paintball/Levels/MP/Paintball_01/Paintball_01": "Ajan Kloss",
    "S9_3/COOP_NT_MC85/COOP_NT_MC85": "MC85 Star Cruiser",
    "S9_3/COOP_NT_FOSD/COOP_NT_FOSD": "First Order Star Destroyer",
    "Levels/Space/SB_DroidBattleShip_01/SB_DroidBattleShip_01": "Ryloth",
    "Levels/Space/SB_Kamino_01/SB_Kamino_01": "Kamino (Space)",
    "Levels/Space/SB_Fondor_01/SB_Fondor_01": "Fondor",
    "Levels/Space/SB_Endor_01/SB_Endor_01": "Endor (Space)",
    "Levels/Space/SB_Resurgent_01/SB_Resurgent_01": "Unknown Regions",
    "S1/Levels/Space/SB_SpaceBear_01/SB_SpaceBear_01": "D'Qar",
}

MODE_NAMES = {
    "HeroesVersusVillains": "Heroes Versus Villains",
    "PlanetaryBattles": "Galactic Assault",
    "Mode1": "Supremacy",
    "Mode9": "CO-OP Attack",
    "ModeDefend": "CO-OP Defend",
    "PlanetaryMissions": "Strike",
    "Mode5": "Extraction",
    "Blast": "Blast",
    "Mode3": "Ewok Hunt",
    "ModeC": "Jetpack Cargo",
    "SpaceBattle": "Starfighter Assault",
    "Mode7": "Hero Starfighters",
    "Mode6": "Hero Showdown",
}


@dataclass
class ServerInfo:
    id: str
    name: str
    creator: str
    player_count: int
    max_player_count: int
    official: bool
    requires_password: bool
    map_id: str = ""
    mode_id: str = ""
    map_name: str = ""
    mode_name: str = ""
    region_code: str = "UNKNOWN"
    mod_count: int = 0
    meta: dict[str, str] = field(default_factory=dict)

    @property
    def display_map(self) -> str:
        if self.map_name:
            return self.map_name
        return MAP_NAMES.get(self.map_id, self.map_id.rsplit("/", 1)[-1] or "-")

    @property
    def display_mode(self) -> str:
        if self.mode_name:
            return self.mode_name
        return MODE_NAMES.get(self.mode_id, self.mode_id or "-")

    @property
    def region_label(self) -> str:
        name = REGION_DISPLAY_NAMES.get(self.region_code)
        if name and self.region_code != "UNKNOWN":
            return f"{name} ({self.region_code})"
        return name or self.region_code

    @property
    def join_url(self) -> str:
        return build_join_url(self.id)


def build_join_url(server_id: str, force_join: bool = False) -> str:
    """Build a Kyber Launcher deep link URL for joining a server."""
    url = f"kl://join_server?server_id={quote(server_id, safe='')}"
    if force_join:
        url += "&force_join=1"
    return url


def resolve_base_url(env: str = "prod", url_override: str = "") -> str:
    if url_override:
        return url_override.rstrip("/")
    host = DEFAULT_HOSTS[env]
    scheme = "http" if env == "local" else "https"
    return f"{scheme}://{host}"


def _read_varint(buf: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        byte = buf[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, offset
        shift += 7


def _decode_fields(buf: bytes) -> list[tuple[int, int, Any]]:
    offset = 0
    fields: list[tuple[int, int, Any]] = []
    length = len(buf)
    while offset < length:
        tag, offset = _read_varint(buf, offset)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if wire_type == 0:
            val, offset = _read_varint(buf, offset)
        elif wire_type == 1:
            val = buf[offset : offset + 8]
            offset += 8
        elif wire_type == 2:
            sub_len, offset = _read_varint(buf, offset)
            val = buf[offset : offset + sub_len]
            offset += sub_len
        elif wire_type == 5:
            val = buf[offset : offset + 4]
            offset += 4
        else:
            raise ValueError(f"Unsupported protobuf wire type: {wire_type}")
        fields.append((field_num, wire_type, val))
    return fields


def _decode_level_setup(buf: bytes) -> tuple[str, str, str, str]:
    map_id = mode_id = map_name = mode_name = ""
    for fn, wt, val in _decode_fields(buf):
        if wt != 2:
            continue
        text = val.decode("utf-8", errors="replace")
        if fn == 1:
            map_id = text
        elif fn == 2:
            mode_id = text
        elif fn == 3:
            map_name = text
        elif fn == 4:
            mode_name = text
    return map_id, mode_id, map_name, mode_name


def _decode_server(buf: bytes) -> ServerInfo:
    fields: dict[int, Any] = {}
    meta: dict[str, str] = {}
    mod_count = 0
    level_setup = ("", "", "", "")

    for fn, wt, val in _decode_fields(buf):
        if fn == 3 and wt == 2:
            level_setup = _decode_level_setup(val)
        elif fn == 8 and wt == 2:
            mod_count += 1
        elif fn == 15 and wt == 2:
            entry = {
                k: v.decode("utf-8", errors="replace")
                for k, w, v in _decode_fields(val)
                if w == 2
            }
            if 1 in entry:
                meta[entry[1]] = entry.get(2, "")
        elif wt == 2:
            fields[fn] = val.decode("utf-8", errors="replace")
        elif wt == 0:
            fields[fn] = val

    raw_region = (fields.get(16) or "").strip().upper()
    if not raw_region:
        pinned_proxy = meta.get("pinned_proxy_id", "")
        raw_region = PROXY_REGIONS.get(pinned_proxy, "UNKNOWN")

    return ServerInfo(
        id=fields.get(1, ""),
        name=fields.get(2, "Unnamed Server"),
        creator=fields.get(4, ""),
        official=bool(fields.get(6, 0)),
        requires_password=bool(fields.get(7, 0)),
        player_count=int(fields.get(9, 0)),
        max_player_count=int(fields.get(10, 0)),
        region_code=raw_region,
        map_id=level_setup[0],
        mode_id=level_setup[1],
        map_name=level_setup[2],
        mode_name=level_setup[3],
        mod_count=mod_count,
        meta=meta,
    )


def fetch_servers(base_url: str, timeout: float = 15.0) -> list[ServerInfo]:
    """Fetch public servers via Kyber's gRPC ServerBrowser.GetServers endpoint."""
    url = f"{base_url.rstrip('/')}{GRPC_GET_SERVERS_PATH}"
    headers = {
        "content-type": "application/grpc",
        "te": "trailers",
        "grpc-accept-encoding": "identity,gzip",
    }
    with httpx.Client(http2=True, timeout=timeout) as client:
        resp = client.post(url, content=b"\x00\x00\x00\x00\x00", headers=headers)
        resp.raise_for_status()

    grpc_status = resp.headers.get("grpc-status")
    if grpc_status and grpc_status != "0":
        grpc_msg = resp.headers.get("grpc-message", "unknown gRPC error")
        raise RuntimeError(f"gRPC error {grpc_status}: {grpc_msg}")

    payload = resp.content
    if len(payload) < 5:
        return []

    compressed_flag, msg_len = struct.unpack(">BI", payload[:5])
    msg_bytes = payload[5 : 5 + msg_len]
    if compressed_flag == 1:
        msg_bytes = gzip.decompress(msg_bytes)

    servers: list[ServerInfo] = []
    for fn, wt, val in _decode_fields(msg_bytes):
        if fn == 3 and wt == 2:
            servers.append(_decode_server(val))
    return servers


def group_by_region(
    servers: list[ServerInfo],
) -> list[tuple[str, str, int, int, list[ServerInfo]]]:
    """Group servers by region and sort regions by online players descending."""
    buckets: dict[str, list[ServerInfo]] = {}
    for srv in servers:
        buckets.setdefault(srv.region_code, []).append(srv)

    grouped: list[tuple[str, str, int, int, list[ServerInfo]]] = []
    for code, items in buckets.items():
        items.sort(key=lambda s: (-s.player_count, -int(s.official), s.name.lower()))
        players = sum(s.player_count for s in items)
        capacity = sum(s.max_player_count for s in items)
        label = items[0].region_label
        grouped.append((code, label, players, capacity, items))

    grouped.sort(key=lambda g: (-g[2], -len(g[4]), g[0]))
    return grouped


def apply_limit(
    grouped: list[tuple[str, str, int, int, list[ServerInfo]]],
    limit: int,
    per_region: bool,
) -> tuple[list[tuple[str, str, int, int, list[ServerInfo], int]], int]:
    """Return display groups with truncation counts when limit > 0."""
    if limit <= 0:
        return [(c, lbl, p, cap, items, 0) for c, lbl, p, cap, items in grouped], 0

    if per_region:
        result = []
        omitted_total = 0
        for code, label, players, capacity, items in grouped:
            shown = items[:limit]
            omitted = len(items) - len(shown)
            omitted_total += omitted
            result.append((code, label, players, capacity, shown, omitted))
        return result, omitted_total

    all_ranked = sorted(
        (srv for _, _, _, _, items in grouped for srv in items),
        key=lambda s: (-s.player_count, -int(s.official), s.name.lower()),
    )
    allowed_ids = {id(srv) for srv in all_ranked[:limit]}

    result = []
    omitted_total = 0
    for code, label, players, capacity, items in grouped:
        shown = [srv for srv in items if id(srv) in allowed_ids]
        omitted = len(items) - len(shown)
        omitted_total += omitted
        result.append((code, label, players, capacity, shown, omitted))
    return result, omitted_total
