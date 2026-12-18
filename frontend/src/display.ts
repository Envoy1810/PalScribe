// Display helpers. Keep every code -> label conversion in this file. Names come
// from the backend's game data (/api/gamedata, from Pal Calc); setGameData() is
// called once at startup, and the humanised code is the fallback for unknown codes.
import type { GameData, LocationKind, PassiveInfo, SpeciesInfo } from "./api";

let speciesByCode = new Map<string, SpeciesInfo>();
let passivesByCode = new Map<string, PassiveInfo>();
let movesByCode = new Map<string, string>();

export function setGameData(gd: GameData) {
  speciesByCode = new Map(gd.species.map((s) => [s.code.toLowerCase(), s]));
  passivesByCode = new Map(gd.passives.map((p) => [p.code.toLowerCase(), p]));
  movesByCode = new Map(gd.moves.map((m) => [m.code.toLowerCase(), m.name]));
}

export const speciesInfo = (code: string) => speciesByCode.get(code.toLowerCase());
export const passiveInfo = (code: string) => passivesByCode.get(code.toLowerCase());

/** Passive code from its English name (the wiki lists passives by name). */
export function passiveCodeByName(name: string): string | undefined {
  const n = name.trim().toLowerCase();
  for (const p of passivesByCode.values()) if (p.name.toLowerCase() === n) return p.code;
  return undefined;
}

/** "SheepBall" -> "Lamball"; unknown codes are humanised ("Male_People02" -> "Male (People02)"). */
export function speciesLabel(code: string): string {
  const known = speciesInfo(code);
  if (known) return known.name;
  const [base, ...variant] = code.split("_");
  const words = base.replace(/([a-z])([A-Z])/g, "$1 $2");
  return variant.length ? `${words} (${variant.join(" ")})` : words;
}

/** "CraftSpeed_up2" -> "Artisan". */
export function passiveLabel(code: string): string {
  const known = passiveInfo(code);
  if (known) return known.name;
  return code
    .replace(/^PAL_/, "")
    .replace(/_PAL$/, "")
    .replace(/_/g, " ")
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .replace(/([a-z])(\d)/gi, "$1 $2")
    .trim();
}

/** Does a passive match a search? Checks its name, its description ("Work Speed +50%") and its code. */
export function passiveMatches(code: string, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  const info = passiveInfo(code);
  return [info?.name, info?.description, code].some((t) => t?.toLowerCase().includes(q));
}

/** "EPalWazaID::IceWall" or "IceWall" -> "Ice Wall"-style game name. */
export function moveLabel(code: string): string {
  const bare = code.replace(/^EPalWazaID::/, "");
  return movesByCode.get(bare.toLowerCase()) ?? bare.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/_/g, " ");
}

export type PassiveTone = "rainbow" | "great" | "good" | "bad" | "neutral";

/** Tone from the passive's rank, as in game: 4+ rainbow (Legend, Diamond Body), 3 gold, 1-2 positive, negative red. */
export function passiveTone(code: string): PassiveTone {
  const rank = passiveInfo(code)?.rank;
  if (rank === undefined) return "neutral";
  if (rank >= 4) return "rainbow";
  if (rank >= 3) return "great";
  if (rank > 0) return "good";
  if (rank < 0) return "bad";
  return "neutral";
}

export const locationLabel: Record<LocationKind, string> = {
  party: "Party",
  palbox: "Palbox",
  base: "Base",
  dps: "Dimensional",
  global: "Global box",
  egg: "Egg",
  other: "Other",
};

export const statLabel: Record<string, string> = {
  hp: "Health",
  stamina: "Stamina",
  attack: "Attack",
  weight: "Carry weight",
  capture_rate: "Capture rate",
  work_speed: "Work speed",
  move_speed: "Move speed",
  exp_bonus: "EXP bonus",
};

export function titleCase(snake: string): string {
  return snake.replace(/_/g, " ").replace(/\b\w/g, (m) => m.toUpperCase());
}

export function relativeTime(iso: string | null): string {
  if (!iso) return "—";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "just now";
  const units: [number, string][] = [
    [60, "minute"],
    [3600, "hour"],
    [86400, "day"],
    [2592000, "month"],
    [31536000, "year"],
  ];
  let label = "";
  for (const [secs, name] of units) {
    if (diff >= secs) {
      const n = Math.floor(diff / secs);
      label = `${n} ${name}${n === 1 ? "" : "s"} ago`;
    }
  }
  return label;
}

export const ivTotal = (ivs: { hp: number; attack: number; defense: number }) => ivs.hp + ivs.attack + ivs.defense;
