import { useMemo, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { useEggs, type Egg, type World } from "../api";
import { ivTotal, moveLabel, passiveInfo, speciesLabel } from "../display";
import { Badge, Card, cx, ErrorBox, GenderIcon, IVBar, Loading, PassiveChip, SectionTitle, Stars } from "../ui";

type Sort = "passives" | "ivs" | "species";

/** Score used to sort bred eggs: sum of passive ranks (rainbow and gold first). */
const passiveScore = (e: Egg) => (e.hatchling?.passives ?? []).reduce((a, p) => a + (passiveInfo(p)?.rank ?? 0), 0);

export function EggsPage() {
  const world = useOutletContext<World>();
  const { data: eggs, error, isLoading } = useEggs(world.id);
  const [sort, setSort] = useState<Sort>("passives");
  const [species, setSpecies] = useState<string>("");

  const bred = useMemo(() => {
    const list = (eggs ?? []).filter((e) => e.hatchling && (!species || e.species === species));
    const by: Record<Sort, (a: Egg, b: Egg) => number> = {
      passives: (a, b) => passiveScore(b) - passiveScore(a),
      ivs: (a, b) => ivTotal(b.hatchling!.ivs) - ivTotal(a.hatchling!.ivs),
      species: (a, b) => speciesLabel(a.species ?? "").localeCompare(speciesLabel(b.species ?? "")),
    };
    return list.sort(by[sort]);
  }, [eggs, sort, species]);

  const bredSpecies = useMemo(
    () => [...new Set((eggs ?? []).filter((e) => e.hatchling).map((e) => e.species ?? ""))].sort(),
    [eggs],
  );

  const plain = useMemo(() => {
    const m = new Map<string, number>();
    (eggs ?? [])
      .filter((e) => !e.hatchling)
      .forEach((e) => {
        const k = `${e.is_alpha ? "BOSS_" : ""}${e.species ?? "?"}`;
        m.set(k, (m.get(k) ?? 0) + 1);
      });
    return [...m.entries()].sort((a, b) => b[1] - a[1]);
  }, [eggs]);

  if (isLoading) return <Loading what="eggs" />;
  if (error) return <ErrorBox error={error} />;

  return (
    <div className="space-y-6">
      <Card>
        <SectionTitle
          right={
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <select
                value={species}
                onChange={(e) => setSpecies(e.target.value)}
                className="rounded-md border border-ink-700 bg-ink-850 px-2 py-1"
              >
                <option value="">All species</option>
                {bredSpecies.map((s) => (
                  <option key={s} value={s}>
                    {speciesLabel(s)}
                  </option>
                ))}
              </select>
              {(["passives", "ivs", "species"] as Sort[]).map((k) => (
                <button
                  key={k}
                  onClick={() => setSort(k)}
                  className={cx("rounded px-2 py-1", sort === k ? "bg-ink-700 text-ink-100" : "text-ink-400 hover:text-ink-100")}
                >
                  {k === "passives" ? "Best passives" : k === "ivs" ? "Best IVs" : "Species"}
                </button>
              ))}
            </div>
          }
        >
          Bred eggs <span className="ml-1 normal-case tracking-normal text-ink-600">({bred.length})</span>
        </SectionTitle>
        <p className="mb-3 text-xs text-ink-400">
          Eggs from the breeding farm already know what will hatch: gender, IVs, passives and moves are decided when the egg is laid.
        </p>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {bred.map((e) => (
            <EggCard key={e.item_id} egg={e} />
          ))}
        </div>
        {bred.length === 0 && <div className="text-sm text-ink-400">No bred eggs in this world right now.</div>}
      </Card>

      <Card>
        <SectionTitle>
          Other eggs <span className="ml-1 normal-case tracking-normal text-ink-600">({plain.reduce((a, [, n]) => a + n, 0)})</span>
        </SectionTitle>
        <p className="mb-3 text-xs text-ink-400">
          Eggs found in the world only store their species. Their traits are rolled when they hatch.
        </p>
        <div className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-3 lg:grid-cols-5">
          {plain.map(([k, n]) => (
            <div key={k} className="flex items-center justify-between gap-2 text-sm">
              <span className="truncate">
                {speciesLabel(k.replace(/^BOSS_/, ""))} {k.startsWith("BOSS_") && <Badge tone="alpha">Alpha</Badge>}
              </span>
              <span className="num text-xs text-ink-400">×{n}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

function EggCard({ egg }: { egg: Egg }) {
  const h = egg.hatchling!;
  return (
    <div className="rounded-lg border border-ink-700 bg-ink-850 p-3">
      <div className="flex items-center gap-1.5">
        <GenderIcon g={h.gender} />
        <span className="font-medium">{speciesLabel(egg.species ?? h.species)}</span>
        {egg.is_alpha && <Badge tone="alpha">Alpha</Badge>}
        {h.is_lucky && <Badge tone="lucky">Lucky</Badge>}
        <span className="ml-auto text-xs">
          <Stars n={h.condenser_stars} />
        </span>
      </div>
      <div className="mt-0.5 text-xs text-ink-600">{egg.egg_type.replace(/^PalEgg_/, "").replace("_", " tier ")}</div>
      <div className="mt-2 flex flex-wrap gap-1">
        {h.passives.map((p) => (
          <PassiveChip key={p} code={p} />
        ))}
        {h.passives.length === 0 && <span className="text-xs text-ink-600">No passives</span>}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
        <IVBar label="H" value={h.ivs.hp} />
        <IVBar label="A" value={h.ivs.attack} />
        <IVBar label="D" value={h.ivs.defense} />
      </div>
      {h.equipped_moves.length > 0 && (
        <div className="mt-2 truncate text-xs text-ink-400">{h.equipped_moves.map(moveLabel).join(" · ")}</div>
      )}
    </div>
  );
}
