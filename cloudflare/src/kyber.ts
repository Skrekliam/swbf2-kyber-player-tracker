/**
 * Kyber gRPC ServerBrowser.GetServers client and protobuf wire decoder
 * for Cloudflare Workers (no Node-only dependencies).
 */

export const GRPC_GET_SERVERS_PATH = "/kyber_api.ServerBrowser/GetServers";

export const REGION_DISPLAY_NAMES: Record<string, string> = {
  NA: "North America",
  SA: "South America",
  EU: "Europe",
  AS: "Asia",
  OC: "Oceania",
  AF: "Africa",
  UNKNOWN: "Unknown Region",
};

export const PROXY_REGIONS: Record<string, string> = {
  "us-ashburn": "NA",
  "us-chicago": "NA",
  "de-nuremberg": "EU",
  "au-sydney": "OC",
};

export const MAP_NAMES: Record<string, string> = {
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
};

export const MODE_NAMES: Record<string, string> = {
  HeroesVersusVillains: "Heroes Versus Villains",
  PlanetaryBattles: "Galactic Assault",
  Mode1: "Supremacy",
  Mode9: "CO-OP Attack",
  ModeDefend: "CO-OP Defend",
  PlanetaryMissions: "Strike",
  Mode5: "Extraction",
  Blast: "Blast",
  Mode3: "Ewok Hunt",
  ModeC: "Jetpack Cargo",
  SpaceBattle: "Starfighter Assault",
  Mode7: "Hero Starfighters",
  Mode6: "Hero Showdown",
};

export interface ServerInfo {
  id: string;
  name: string;
  creator: string;
  playerCount: number;
  maxPlayerCount: number;
  official: boolean;
  requiresPassword: boolean;
  regionCode: string;
  displayMode: string;
  displayMap: string;
  modCount: number;
}

export interface RegionBucket {
  regionCode: string;
  regionName: string;
  players: number;
  capacity: number;
  servers: ServerInfo[];
  activeServers: number;
}

export function buildJoinUrl(serverId: string, forceJoin = false): string {
  const url = `kl://join_server?server_id=${encodeURIComponent(serverId)}`;
  return forceJoin ? `${url}&force_join=1` : url;
}

const textDecoder = new TextDecoder("utf-8");

type ProtoField =
  | { fieldNum: number; wireType: 0; value: number }
  | { fieldNum: number; wireType: 1 | 5; value: Uint8Array }
  | { fieldNum: number; wireType: 2; value: Uint8Array };

function readVarint(buf: Uint8Array, offset: number): [number, number] {
  let value = 0n;
  let shift = 0n;
  let i = offset;
  while (i < buf.length) {
    const byte = buf[i++];
    value |= BigInt(byte & 0x7f) << shift;
    if ((byte & 0x80) === 0) {
      return [Number(value), i];
    }
    shift += 7n;
  }
  throw new Error("Truncated protobuf varint");
}

function decodeFields(buf: Uint8Array): ProtoField[] {
  const fields: ProtoField[] = [];
  let offset = 0;
  while (offset < buf.length) {
    const [tag, nextOffset] = readVarint(buf, offset);
    offset = nextOffset;
    const fieldNum = tag >>> 3;
    const wireType = tag & 0x07;

    if (wireType === 0) {
      const [val, afterVal] = readVarint(buf, offset);
      offset = afterVal;
      fields.push({ fieldNum, wireType: 0, value: val });
    } else if (wireType === 1) {
      fields.push({
        fieldNum,
        wireType: 1,
        value: buf.subarray(offset, offset + 8),
      });
      offset += 8;
    } else if (wireType === 2) {
      const [subLen, afterLen] = readVarint(buf, offset);
      offset = afterLen;
      fields.push({
        fieldNum,
        wireType: 2,
        value: buf.subarray(offset, offset + subLen),
      });
      offset += subLen;
    } else if (wireType === 5) {
      fields.push({
        fieldNum,
        wireType: 5,
        value: buf.subarray(offset, offset + 4),
      });
      offset += 4;
    } else {
      throw new Error(`Unsupported protobuf wire type: ${wireType}`);
    }
  }
  return fields;
}

function decodeLevelSetup(buf: Uint8Array): {
  mapId: string;
  modeId: string;
  mapName: string;
  modeName: string;
} {
  let mapId = "";
  let modeId = "";
  let mapName = "";
  let modeName = "";
  for (const field of decodeFields(buf)) {
    if (field.wireType !== 2) continue;
    const text = textDecoder.decode(field.value);
    if (field.fieldNum === 1) mapId = text;
    else if (field.fieldNum === 2) modeId = text;
    else if (field.fieldNum === 3) mapName = text;
    else if (field.fieldNum === 4) modeName = text;
  }
  return { mapId, modeId, mapName, modeName };
}

function decodeServer(buf: Uint8Array): ServerInfo {
  const strFields = new Map<number, string>();
  const numFields = new Map<number, number>();
  const meta: Record<string, string> = {};
  let modCount = 0;
  let levelSetup = { mapId: "", modeId: "", mapName: "", modeName: "" };

  for (const field of decodeFields(buf)) {
    if (field.fieldNum === 3 && field.wireType === 2) {
      levelSetup = decodeLevelSetup(field.value);
    } else if (field.fieldNum === 8 && field.wireType === 2) {
      modCount += 1;
    } else if (field.fieldNum === 15 && field.wireType === 2) {
      let key = "";
      let val = "";
      for (const kv of decodeFields(field.value)) {
        if (kv.wireType !== 2) continue;
        if (kv.fieldNum === 1) key = textDecoder.decode(kv.value);
        else if (kv.fieldNum === 2) val = textDecoder.decode(kv.value);
      }
      if (key) meta[key] = val;
    } else if (field.wireType === 2) {
      strFields.set(field.fieldNum, textDecoder.decode(field.value));
    } else if (field.wireType === 0) {
      numFields.set(field.fieldNum, field.value);
    }
  }

  let regionCode = (strFields.get(16) ?? "").trim().toUpperCase();
  if (!regionCode) {
    const pinnedProxy = meta["pinned_proxy_id"] ?? "";
    regionCode = PROXY_REGIONS[pinnedProxy] ?? "UNKNOWN";
  }

  const displayMap =
    levelSetup.mapName ||
    MAP_NAMES[levelSetup.mapId] ||
    levelSetup.mapId.split("/").pop() ||
    "-";
  const displayMode =
    levelSetup.modeName ||
    MODE_NAMES[levelSetup.modeId] ||
    levelSetup.modeId ||
    "-";

  return {
    id: strFields.get(1) ?? "",
    name: strFields.get(2) ?? "Unnamed Server",
    creator: strFields.get(4) ?? "",
    official: Boolean(numFields.get(6) ?? 0),
    requiresPassword: Boolean(numFields.get(7) ?? 0),
    playerCount: numFields.get(9) ?? 0,
    maxPlayerCount: numFields.get(10) ?? 0,
    regionCode,
    displayMode,
    displayMap,
    modCount,
  };
}

async function gunzip(bytes: Uint8Array): Promise<Uint8Array> {
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  const stream = new Blob([copy]).stream().pipeThrough(new DecompressionStream("gzip"));
  const buf = await new Response(stream).arrayBuffer();
  return new Uint8Array(buf);
}

export async function fetchServers(baseUrl: string): Promise<ServerInfo[]> {
  const url = `${baseUrl.replace(/\/+$/, "")}${GRPC_GET_SERVERS_PATH}`;
  const resp = await fetch(url, {
    method: "POST",
    headers: {
      "content-type": "application/grpc",
      "grpc-accept-encoding": "identity,gzip",
    },
    body: new Uint8Array([0, 0, 0, 0, 0]),
  });

  if (!resp.ok) {
    throw new Error(`HTTP ${resp.status} from Kyber API`);
  }

  const grpcStatus = resp.headers.get("grpc-status");
  if (grpcStatus && grpcStatus !== "0") {
    const msg = resp.headers.get("grpc-message") ?? "unknown gRPC error";
    throw new Error(`gRPC error ${grpcStatus}: ${msg}`);
  }

  const payload = new Uint8Array(await resp.arrayBuffer());
  if (payload.length < 5) {
    return [];
  }

  const compressedFlag = payload[0];
  const view = new DataView(payload.buffer, payload.byteOffset, payload.byteLength);
  const msgLen = view.getUint32(1, false);
  let msgBytes: Uint8Array = payload.subarray(5, 5 + msgLen);
  if (compressedFlag === 1) {
    msgBytes = await gunzip(msgBytes);
  }

  const servers: ServerInfo[] = [];
  for (const field of decodeFields(msgBytes)) {
    if (field.fieldNum === 3 && field.wireType === 2) {
      servers.push(decodeServer(field.value));
    }
  }
  return servers;
}

export function groupByRegion(servers: ServerInfo[]): RegionBucket[] {
  const buckets = new Map<string, ServerInfo[]>();
  for (const srv of servers) {
    const list = buckets.get(srv.regionCode);
    if (list) list.push(srv);
    else buckets.set(srv.regionCode, [srv]);
  }

  const grouped: RegionBucket[] = [];
  for (const [code, items] of buckets.entries()) {
    items.sort(
      (a, b) =>
        b.playerCount - a.playerCount ||
        Number(b.official) - Number(a.official) ||
        a.name.toLowerCase().localeCompare(b.name.toLowerCase()),
    );
    grouped.push({
      regionCode: code,
      regionName: REGION_DISPLAY_NAMES[code] ?? code,
      players: items.reduce((sum, s) => sum + s.playerCount, 0),
      capacity: items.reduce((sum, s) => sum + s.maxPlayerCount, 0),
      activeServers: items.filter((s) => s.playerCount > 0).length,
      servers: items,
    });
  }

  grouped.sort(
    (a, b) =>
      b.players - a.players ||
      b.servers.length - a.servers.length ||
      a.regionCode.localeCompare(b.regionCode),
  );
  return grouped;
}
