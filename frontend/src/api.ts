// Types mirror backend/src/palscribe/model/models.py.
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

export type LocationKind = "party" | "palbox" | "base" | "dps" | "global" | "other" | "egg";

export interface Pal {
  instance_id: string;
  character_id: string;
  species: string;
  is_alpha: boolean;
  is_lucky: boolean;
  gender: "male" | "female" | null;
  nickname: string | null;
  level: number;
  exp: number;
  condenser_stars: number;
  ivs: { hp: number; attack: number; defense: number };
  souls: { hp: number; attack: number; defense: number; craft_speed: number };
  passives: string[];
  equipped_moves: string[];
  mastered_moves: string[];
  owner_uid: string | null;
  owner_name: string | null;
  location: { kind: LocationKind; container_id: string | null; slot: number | null; base_id: string | null };
  source: "level" | "dps" | "global";
  trust: number;
  hunger: number | null;
  sanity: number | null;
  sick: string | null;
  on_expedition: boolean;
  owned_at: string | null;
}

export interface StatusPoints {
  hp: number;
  stamina: number;
  attack: number;
  weight: number;
  capture_rate: number;
  work_speed: number;
  move_speed: number;
  exp_bonus: number;
  other: Record<string, number>;
}

export interface Player {
  uid: string;
  name: string | null;
  level: number;
  exp: number;
  status_points: StatusPoints;
  ex_status_points: Record<string, number>;
  progress: Record<string, number>;
  paldeck: { unlocked: number; captured_species: number; capture_counts: Record<string, number> };
  party_container_id: string | null;
  palbox_container_id: string | null;
  pal_count: number;
  last_online: string | null;
}

export interface Egg {
  item_id: string;
  egg_type: string;
  species: string | null;
  is_alpha: boolean;
  hatchling: Pal | null;
}

export interface PlayerPoint {
  uid: string;
  name: string | null;
  level: number;
  pal_count: number;
  paldeck_captured: number;
}

export interface Snapshot {
  id: number;
  saved_at: string;
  in_game_day: number | null;
  pal_count: number;
  egg_count: number;
  players: PlayerPoint[];
}

export interface PalChange {
  instance_id: string;
  species: string;
  owner_uid: string | null;
  level: number;
  previous_level: number | null;
}

export interface Changes {
  since: Snapshot;
  until: Snapshot;
  new_pals: PalChange[];
  gone_pals: PalChange[];
  leveled_pals: PalChange[];
}

export interface WorldSummary {
  id: string;
  steam_id: string;
  name: string | null;
  host_name: string | null;
  host_level: number | null;
  in_game_day: number | null;
  last_saved: string;
  shared: boolean; // received from a friend through a share code
}

export interface World extends WorldSummary {
  settings: Record<string, number | boolean | string>;
  players: Player[];
  base_ids: string[];
}

export interface SpeciesInfo {
  code: string;
  name: string;
  dex: number;
  variant: boolean;
  breeding_power: number;
  male_probability: number;
  wild: boolean;
  rarity: number | null;
  work: Record<string, number>;
}

export interface PassiveInfo {
  code: string;
  name: string;
  rank: number;
  description: string | null;
  standard: boolean;
  surgery_cost: number | null; // gold at the Pal Surgery Table; null = can't be implanted
  surgery_item: string | null; // implant item id, or null when gold alone is enough
}

export interface GameData {
  species: SpeciesInfo[];
  passives: PassiveInfo[];
  moves: { code: string; name: string; element: string | null }[];
}

// Mirrors backend/src/palscribe/breeding/plan.py.
export interface BreedRequest {
  target: string;
  passives: string[];
  owners: string[] | null; // null = everyone's pals
  include_base: boolean;
  allow_wild: boolean;
  include_eggs: boolean;
  max_final_junk: number;
  max_depth?: number;
  use_reversers?: boolean;
  use_surgery?: boolean;
  max_gold?: number | null;
}

export interface PlanPal {
  id: number;
  kind: "owned" | "wild" | "bred";
  species: string;
  gender: "male" | "female" | null;
  gender_flexible: boolean; // this pal and its partner just need opposite genders, either way round
  gender_partner: string | null;
  reverser?: "flip" | "if_needed" | null; // flip: owned pal of the other gender; if_needed: flip it if it hatches wrong
  passives: string[];
  junk: number;
  pal: Pal | null;
  probability: number | null;
  expected_eggs: number | null;
  total_eggs: number;
  parents: PlanPal[];
}

export interface PlanStep {
  number: number;
  child_id: number;
  child_species: string;
  child_passives: string[];
  child_junk: number;
  parent_ids: [number, number];
  probability: number;
  expected_eggs: number;
}

export interface BreedPlan {
  found: boolean;
  reason: string | null;
  target: string;
  passives: string[];
  total_eggs: number | null;
  steps: PlanStep[];
  tree: PlanPal | null;
  surgery?: SurgeryPlan | null;
  reversers?: number; // gender reversers it surely uses
  reversers_if_needed?: number; // more it may use
  stats: Record<string, number>;
}

export interface SurgeryPlan {
  pal_id: number; // the tree's root
  add: { code: string; gold: number; implant: string | null; disposable: boolean }[];
  overwrite: number; // unwanted passives the new ones replace
  gold: number;
}

export interface Supplies {
  gold: { uid: string; name: string | null; gold: number }[];
  reversers: number;
  implants: { item: string; passive: string; count: number; disposable: boolean; places: string[] }[];
}

/** Gold, gender reversers and surgery implants the chosen players can use (null owners = everyone). */
export const useSupplies = (worldId: string, owners: string[] | null) =>
  useQuery({
    queryKey: ["supplies", worldId, owners?.join(",") ?? null],
    queryFn: () =>
      get<Supplies>(
        `/api/worlds/${worldId}/breeding/supplies` + (owners ? `?owners=${encodeURIComponent(owners.join(","))}` : ""),
      ),
    staleTime: 30_000,
  });

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}: ${await res.text()}`);
  return res.json() as Promise<T>;
}

// Data only changes when the game saves. The backend pushes an event when that
// happens (useLiveReload); the slow refetch is just a fallback.
const live = { staleTime: 30_000, refetchInterval: 5 * 60_000 };

export const useWorlds = () => useQuery({ queryKey: ["worlds"], queryFn: () => get<WorldSummary[]>("/api/worlds"), ...live });

export const useWorld = (id: string) =>
  useQuery({ queryKey: ["world", id], queryFn: () => get<World>(`/api/worlds/${id}`), ...live });

export const usePals = (id: string) =>
  useQuery({ queryKey: ["pals", id], queryFn: () => get<Pal[]>(`/api/worlds/${id}/pals`), ...live });

export const useGameData = () =>
  useQuery({ queryKey: ["gamedata"], queryFn: () => get<GameData>("/api/gamedata"), staleTime: Infinity });

export async function solveBreeding(worldId: string, req: BreedRequest): Promise<BreedPlan> {
  const res = await fetch(`/api/worlds/${worldId}/breeding/solve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}: ${await res.text()}`);
  return res.json() as Promise<BreedPlan>;
}

export const useEggs = (id: string) =>
  useQuery({ queryKey: ["eggs", id], queryFn: () => get<Egg[]>(`/api/worlds/${id}/eggs`), ...live });

export const useHistory = (id: string) =>
  useQuery({ queryKey: ["history", id], queryFn: () => get<Snapshot[]>(`/api/worlds/${id}/history`), ...live });

export const useChanges = (id: string, since?: number) =>
  useQuery({
    queryKey: ["history", id, "changes", since ?? null],
    queryFn: () => get<Changes | null>(`/api/worlds/${id}/history/changes${since ? `?since=${since}` : ""}`),
    ...live,
  });

/**
 * Subscribes to /api/events and refreshes a world's data when the game saves it.
 * Returns the time of the last save event seen for that world (null until one arrives).
 */
export function useLiveReload(worldId: string): Date | null {
  const qc = useQueryClient();
  const [lastEvent, setLastEvent] = useState<Date | null>(null);
  useEffect(() => {
    const source = new EventSource("/api/events");
    source.onmessage = (msg) => {
      const e = JSON.parse(msg.data) as { type: string; world_id: string };
      if (e.type !== "world_saved") return;
      qc.invalidateQueries({ queryKey: ["worlds"] });
      if (e.world_id !== worldId) return;
      for (const key of ["world", "pals", "eggs", "history"]) qc.invalidateQueries({ queryKey: [key, worldId] });
      setLastEvent(new Date());
    };
    return () => source.close();
  }, [qc, worldId]);
  return lastEvent;
}

/**
 * A JSON document saved by the backend under ~/.palscribe/store (never in the browser
 * or online). `save` updates the screen at once and writes in the background, in order.
 */
export function useStoredDoc<T>(name: "chains" | "passive_sets", fallback: T) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["store", name], queryFn: () => get<T | null>(`/api/store/${name}`), staleTime: Infinity });
  const save = (value: T) => {
    qc.setQueryData(["store", name], value);
    writes[name] = (writes[name] ?? Promise.resolve()).then(() =>
      fetch(`/api/store/${name}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) }).then(
        (r) => {
          if (!r.ok) console.error(`Saving ${name} failed: ${r.status}`);
        },
        (e) => console.error(`Saving ${name} failed`, e),
      ),
    );
  };
  return { data: q.data ?? fallback, ready: q.isSuccess, error: q.error, save };
}
const writes: Record<string, Promise<void>> = {};

export interface SaveFolder {
  save_root: string;
  standard_root: string;
  custom: boolean;
  from_env: boolean;
  worlds: number;
}

export const useSaveFolder = () =>
  useQuery({ queryKey: ["save-folder"], queryFn: () => get<SaveFolder>("/api/settings/save-folder") });

/** Opens a folder dialog on this PC; null if cancelled. */
export async function pickSaveFolder(): Promise<string | null> {
  const res = await fetch("/api/settings/save-folder/pick", { method: "POST" });
  if (!res.ok) throw new Error(await res.text());
  return ((await res.json()) as { path: string | null }).path;
}

/** Saves the folder (null = back to the standard one). Throws with the server's message if no worlds are there. */
export async function setSaveFolder(path: string | null): Promise<SaveFolder> {
  const res = await fetch("/api/settings/save-folder", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
  if (!res.ok) {
    let msg = await res.text();
    try {
      msg = (JSON.parse(msg) as { detail: string }).detail;
    } catch {
      /* plain text */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<SaveFolder>;
}

export interface PalStats {
  baseHp: number;
  baseAttack: number;
  baseDefense: number;
  baseWorkSpeed: number;
  trustHp: number;
  trustAttack: number;
  trustDefense: number;
  trustWorkSpeed: number;
  stamina: number;
  slowWalkSpeed: number;
  walkSpeed: number;
  runSpeed: number;
  rideSprintSpeed: number;
  transportSpeed: number;
  swimSpeed: number;
  swimDashSpeed: number;
  expRatio: number;
  maxHpRate: number;
  receiveDamageRate: number;
  inflictDamageRate: number;
  captureRate: number;
}

/** One pal's reference entry: wiki data (CC BY-SA 4.0) plus breeding info. */
export interface DexEntry {
  code: string;
  name: string;
  dex: number | null;
  variant: boolean;
  dex_label: string;
  can_breed: boolean;
  rarity: number | null;
  breeding_power: number | null;
  male_probability: number | null;
  wild_levels: [number, number] | null;
  elements: string[];
  size: string;
  nocturnal: boolean;
  hunger: number | null;
  sell_price: number | null;
  gear: string;
  egg: string;
  partner: {
    name: string;
    description: string;
    type: string;
    scale: { effect: string; target: string; values: (string | null)[] }[];
  };
  work: Record<string, number>;
  passives: string[];
  active: { name: string; level: number; element: string; power: number | null; cooldown: number | null }[];
  stats: PalStats | null;
  alpha_stats: PalStats | null;
  wiki_page: string;
  has_wiki_data: boolean;
}

export const useEncyclopedia = () =>
  useQuery({ queryKey: ["encyclopedia"], queryFn: () => get<DexEntry[]>("/api/encyclopedia"), staleTime: Infinity });

export const useParents = (code: string) =>
  useQuery({
    queryKey: ["parents", code],
    queryFn: () => get<{ a: string; b: string; genders: [string, string] | null }[]>(`/api/encyclopedia/${code}/parents`),
    staleTime: Infinity,
  });

export const useWikiSearch = (q: string) =>
  useQuery({
    queryKey: ["wiki-search", q],
    queryFn: () => get<{ title: string; url: string }[]>(`/api/wiki/search?q=${encodeURIComponent(q)}`),
    enabled: q.trim().length > 0,
    staleTime: 5 * 60_000,
    retry: 0,
  });

export const useWikiPage = (title: string) =>
  useQuery({
    queryKey: ["wiki-page", title],
    queryFn: () => get<{ title: string; html: string; url: string }>(`/api/wiki/page?title=${encodeURIComponent(title)}`),
    staleTime: 30 * 60_000,
    retry: 0,
  });

// --- Sharing worlds with friends through a relay ---------------------------------

export interface SharingStatus {
  relay: { url: string; ready: boolean; version?: number | null } | null;
  token_url: string; // Cloudflare "Create API token" page with the relay's permissions filled in
  worlds: Record<string, { code: string; uploaded_at: number | null; size: number | null; error: string | null }>;
  subscriptions: {
    room: string;
    relay: string;
    world_id: string | null;
    synced_at: number | null;
    checked_at: number | null;
    error: string | null;
  }[];
}

export const useSharing = () =>
  useQuery({ queryKey: ["sharing"], queryFn: () => get<SharingStatus>("/api/sharing"), refetchInterval: 5000 });

/** Calls a sharing endpoint; throws with the server's message on failure. */
export async function sharingCall(method: "PUT" | "POST" | "DELETE", path: string, body?: unknown): Promise<SharingStatus> {
  const res = await fetch(`/api/sharing${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let msg = await res.text();
    try {
      msg = (JSON.parse(msg) as { detail: string }).detail;
    } catch {
      /* plain text */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<SharingStatus>;
}

// --- Exporting and importing breeding chains ---------------------------------------

export interface ExportChain {
  plan: BreedPlan;
  query: string;
  saved_at: string;
  done: number[]; // steps already done when exported
}

export interface ChainFile {
  format: string;
  version: number;
  app_version: string;
  exported_at: string;
  world: { id: string; name: string };
  chains: ExportChain[];
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) {
    let msg = await res.text();
    try {
      const detail = (JSON.parse(msg) as { detail: unknown }).detail;
      msg = typeof detail === "string" ? detail : "That didn't work. Check what you pasted.";
    } catch {
      /* plain text */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

/** Builds the copy-paste code and JSON; with toFile, also asks where to save a .json file. */
export const exportChains = (world: { id: string; name: string }, chains: ExportChain[], toFile: boolean) =>
  postJson<{ code: string; json_text: string; file: string | null; cancelled: boolean }>("/api/chains/export", {
    world,
    chains,
    to_file: toFile,
  });

/** Checks a pasted code or a file's text; nothing is saved until the chains are added. */
export const importChains = (text: string) => postJson<ChainFile>("/api/chains/import", { text });

// --- Team chains: chains shared by everyone in a shared world ----------------------

export interface TeamTick {
  done: boolean;
  at: number;
  by: string;
  mine: boolean;
}

export interface TeamChain {
  id: string;
  mine: boolean;
  owner: string;
  plan: BreedPlan;
  query: string;
  saved_at: string;
  baseline: Record<string, string[]>;
  shared_at: number;
  ticks: Record<string, TeamTick>;
}

export interface TeamState {
  status: "off" | "connecting" | "ready" | "waiting_host" | "relay_outdated" | "error";
  error?: string | null;
  host?: boolean;
  me?: { uid: string; name: string } | null;
  members?: { name: string; me: boolean; updated: number }[];
  chains?: TeamChain[];
}

export const useTeam = (worldId: string) =>
  useQuery({
    queryKey: ["team", worldId],
    queryFn: () => get<TeamState>(`/api/worlds/${worldId}/team`),
    refetchInterval: (q) => (q.state.data?.status === "connecting" ? 2_000 : 10_000),
  });

/** Calls a team endpoint and returns the new team state; throws with the server's message. */
export async function teamCall(worldId: string, method: "PUT" | "POST" | "DELETE", path: string, body?: unknown): Promise<TeamState> {
  const res = await fetch(`/api/worlds/${worldId}/team${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let msg = await res.text();
    try {
      const detail = (JSON.parse(msg) as { detail: unknown }).detail;
      msg = typeof detail === "string" ? detail : "That didn't work.";
    } catch {
      /* plain text */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<TeamState>;
}
