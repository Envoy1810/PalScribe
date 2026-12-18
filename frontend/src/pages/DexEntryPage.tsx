import { useMemo, useState } from "react";
import { Link, useOutletContext, useParams } from "react-router-dom";
import { useEncyclopedia, useParents, usePals, type DexEntry, type PalStats, type World } from "../api";
import { passiveCodeByName, speciesLabel } from "../display";
import { ElementChip, WORK_TYPES } from "../elements";
import { Card, cx, ErrorBox, GenderIcon, Loading, PassiveChip, SectionTitle } from "../ui";
import { WikiCredit } from "./DexPage";

/** One pal's reference page: the wiki's Basics, Skills and Stats tabs on one page, plus links into the save. */
export function DexEntryPage() {
  const world = useOutletContext<World>();
  const { code = "" } = useParams();
  const { data: entries, isLoading, error } = useEncyclopedia();
  const { data: pals } = usePals(world.id);

  const index = entries?.findIndex((e) => e.code.toLowerCase() === code.toLowerCase()) ?? -1;
  const e = index >= 0 ? entries![index] : undefined;
  const owned = useMemo(() => (pals ?? []).filter((p) => e && p.species.toLowerCase() === e.code.toLowerCase()), [pals, e]);

  if (isLoading) return <Loading what="the Paldeck" />;
  if (error) return <ErrorBox error={error} />;
  if (!e) return <div className="text-ink-400">No pal with code {code}.</div>;

  const prev = entries![index - 1];
  const next = entries![index + 1];
  const base = `/w/${world.id}`;
  const btn = "rounded-md px-3 py-1.5 text-sm transition";

  return (
    <div className="space-y-4">
      <div className="flex items-center text-sm">
        <Link to={`${base}/dex`} className="text-ink-400 hover:text-ink-100">
          ← All pals
        </Link>
        <span className="ml-auto flex gap-3">
          {prev && (
            <Link to={`${base}/dex/${prev.code}`} className="text-ink-400 hover:text-ink-100">
              ‹ #{prev.dex_label} {prev.name}
            </Link>
          )}
          {next && (
            <Link to={`${base}/dex/${next.code}`} className="text-ink-400 hover:text-ink-100">
              #{next.dex_label} {next.name} ›
            </Link>
          )}
        </span>
      </div>

      <Card>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <div>
            <div className="num text-sm text-ink-400">#{e.dex_label}</div>
            <div className="text-3xl font-semibold">{e.name}</div>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {e.elements.filter(Boolean).map((x) => (
                <ElementChip key={x} element={x} />
              ))}
            </div>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
            {world.players.map((p) => {
              const n = p.paldeck.capture_counts[e.code] ?? Object.entries(p.paldeck.capture_counts).find(([k]) => k.toLowerCase() === e.code.toLowerCase())?.[1] ?? 0;
              return (
                <div key={p.uid}>
                  <div className="text-xs text-ink-400">{p.name}</div>
                  <div className={cx("num", n >= 5 ? "text-gold-400" : n ? "text-ink-100" : "text-ink-600")}>
                    {n ? `${Math.min(n, 10)}/10 caught` : "not caught"}
                  </div>
                </div>
              );
            })}
          </div>
          <div className="ml-auto flex flex-wrap gap-1.5">
            {e.can_breed && (
              <Link to={`${base}/breeding?target=${e.code}`} className={cx(btn, "bg-pal-500 font-semibold text-ink-950 hover:bg-pal-400")}>
                Breed this pal
              </Link>
            )}
            {owned.length > 0 && (
              <Link to={`${base}/pals?species=${e.code}`} className={cx(btn, "border border-ink-700 text-ink-300 hover:border-pal-500 hover:text-ink-100")}>
                Your {e.name} ({owned.length})
              </Link>
            )}
            <Link to={`${base}/wiki?page=${encodeURIComponent(e.wiki_page)}`} className={cx(btn, "border border-ink-700 text-ink-300 hover:border-pal-500 hover:text-ink-100")}>
              Wiki page
            </Link>
          </div>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Basics e={e} />
        <Skills e={e} />
        <Stats e={e} />
      </div>

      {e.can_breed && <HowToBreed e={e} worldId={world.id} ownedSpecies={new Set((pals ?? []).map((p) => p.species.toLowerCase()))} />}
      <WikiCredit />
    </div>
  );
}

function Row({ label, children, title }: { label: string; children: React.ReactNode; title?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1 text-sm" title={title}>
      <span className="text-ink-400">{label}</span>
      <span className="text-right text-ink-100">{children}</span>
    </div>
  );
}

function Basics({ e }: { e: DexEntry }) {
  const p = e.partner;
  return (
    <Card>
      <SectionTitle>Basics</SectionTitle>
      <Row label="Size">{e.size || "—"}</Row>
      {e.rarity !== null && <Row label="Rarity">{e.rarity}</Row>}
      {e.wild_levels && (
        <Row label="Wild levels">
          {e.wild_levels[0]}–{e.wild_levels[1]}
        </Row>
      )}

      <h3 className="mt-4 text-xs font-semibold tracking-widest text-ink-400 uppercase">Partner skill</h3>
      <div className="mt-1.5 rounded-md border border-ink-700 bg-ink-850 p-2.5">
        <div className="flex items-baseline gap-2">
          <span className="font-semibold">{p.name || "—"}</span>
          {p.type && <span className="text-[11px] text-ink-400">{p.type}</span>}
        </div>
        {p.description && <div className="mt-1 text-sm whitespace-pre-line text-ink-300">{p.description}</div>}
        {p.scale.length > 0 && (
          <div className="mt-2 space-y-1">
            {p.scale.map((s) => (
              <div key={s.effect + s.target} className="text-xs" title="Values at partner skill level 1 / 2 / 3 / 4 / 5 (condensation 0 to 4 stars)">
                <div className="text-ink-400">
                  {s.effect}
                  {s.target ? ` · ${s.target}` : ""}
                </div>
                <div className="num text-pal-400">{s.values.map((v) => v ?? "?").join(" / ")}</div>
              </div>
            ))}
            <div className="text-[11px] text-ink-600">Lv 1 / 2 / 3 / 4 / 5</div>
          </div>
        )}
        {e.gear && <div className="mt-2 text-xs text-ink-400">Needs: {e.gear}</div>}
      </div>

      <h3 className="mt-4 text-xs font-semibold tracking-widest text-ink-400 uppercase">Work suitability</h3>
      <div className="mt-1.5 grid grid-cols-2 gap-1">
        {WORK_TYPES.map((w) => {
          const lv = e.work[w] ?? 0;
          return (
            <div key={w} className={cx("flex justify-between rounded px-2 py-1 text-xs", lv ? "bg-ink-850 text-ink-100" : "text-ink-600")}>
              <span>{w}</span>
              <span className={cx("num", lv > 0 && "font-semibold text-pal-400")}>Lv {lv}</span>
            </div>
          );
        })}
      </div>

      <h3 className="mt-4 text-xs font-semibold tracking-widest text-ink-400 uppercase">Basic information</h3>
      <Row label="Hunger">
        {e.hunger !== null ? (
          <span title={`${e.hunger} of 10`}>
            <span className="text-gold-400">{"●".repeat(Math.min(10, e.hunger))}</span>
            <span className="text-ink-700">{"●".repeat(Math.max(0, 10 - e.hunger))}</span>
          </span>
        ) : (
          "—"
        )}
      </Row>
      <Row label="Nocturnal">{e.nocturnal ? "Yes" : "No"}</Row>
      <Row label="Sell price">{e.sell_price !== null ? e.sell_price.toLocaleString() : "Unknown"}</Row>
      {e.egg && <Row label="Egg">{e.egg}</Row>}
      {e.male_probability !== null && <Row label="Male / female">{Math.round(e.male_probability * 100)}% / {Math.round((1 - e.male_probability) * 100)}%</Row>}
      {e.breeding_power !== null && <Row label="Breeding power">{e.breeding_power}</Row>}
    </Card>
  );
}

function Skills({ e }: { e: DexEntry }) {
  return (
    <Card>
      <SectionTitle>Skills</SectionTitle>
      <h3 className="text-xs font-semibold tracking-widest text-ink-400 uppercase">Natural passive skills</h3>
      <div className="mt-1.5 flex flex-wrap gap-1">
        {e.passives.length === 0 && <span className="text-sm text-ink-400">None</span>}
        {e.passives.map((name) => {
          const c = passiveCodeByName(name);
          return c ? <PassiveChip key={name} code={c} /> : <span key={name} className="rounded-md border border-ink-700 px-1.5 py-0.5 text-xs">{name}</span>;
        })}
      </div>

      <h3 className="mt-4 text-xs font-semibold tracking-widest text-ink-400 uppercase">Active skills</h3>
      <ol className="mt-1.5 space-y-1">
        {e.active.map((a) => (
          <li key={a.name + a.level} className="flex items-center gap-2 rounded-md bg-ink-850 px-2 py-1.5 text-sm">
            <span className="num w-12 shrink-0 text-xs text-ink-400">Lv {a.level}</span>
            <span className="min-w-0 flex-1 truncate">{a.name}</span>
            {a.element && <ElementChip element={a.element} small />}
            <span className="num w-10 text-right font-semibold" title={a.cooldown ? `Cooldown ${a.cooldown}s` : undefined}>
              {a.power ?? "—"}
            </span>
          </li>
        ))}
        {e.active.length === 0 && <li className="text-sm text-ink-400">Not listed on the wiki yet.</li>}
      </ol>
      <div className="mt-1 text-[11px] text-ink-600">Number on the right is power; hover it for the cooldown.</div>
    </Card>
  );
}

function Stats({ e }: { e: DexEntry }) {
  const s = e.stats;
  const a = e.alpha_stats;
  const [more, setMore] = useState(false);
  if (!s) {
    return (
      <Card>
        <SectionTitle>Stats</SectionTitle>
        <div className="text-sm text-ink-400">Not on the wiki yet.</div>
      </Card>
    );
  }
  const v = (k: keyof PalStats, suffix = "") => {
    const alpha = a && a[k] !== s[k] ? a[k] : null;
    return (
      <>
        {s[k] ?? "—"}
        {suffix}
        {alpha !== null && (
          <span className="ml-1 text-bad-400" title="Alpha">
            ({alpha}
            {suffix})
          </span>
        )}
      </>
    );
  };
  return (
    <Card>
      <SectionTitle right={a ? <span className="text-xs text-bad-400">(alpha values in red)</span> : undefined}>Stats</SectionTitle>
      <h3 className="text-xs font-semibold tracking-widest text-ink-400 uppercase">Core</h3>
      <Row label="Health">{v("baseHp")}</Row>
      <Row label="Attack">{v("baseAttack")}</Row>
      <Row label="Defense">{v("baseDefense")}</Row>
      <Row label="Work speed">{v("baseWorkSpeed")}</Row>
      <Row label="Trust health" title="Health gained per trust level">{v("trustHp")}</Row>
      <Row label="Trust attack">{v("trustAttack")}</Row>
      <Row label="Trust defense">{v("trustDefense")}</Row>

      <button onClick={() => setMore(!more)} className="mt-3 flex w-full items-center justify-between text-xs font-semibold tracking-widest text-ink-400 uppercase hover:text-ink-100">
        Movement and encounter scaling <span>{more ? "▴" : "▾"}</span>
      </button>
      {more && (
        <>
          <Row label="Stamina">{v("stamina")}</Row>
          <Row label="Riding sprint speed">{v("rideSprintSpeed")}</Row>
          <Row label="Run speed">{v("runSpeed")}</Row>
          <Row label="Walk speed">{v("walkSpeed")}</Row>
          <Row label="Slow walk speed">{v("slowWalkSpeed")}</Row>
          <Row label="Swim dash speed">{v("swimDashSpeed")}</Row>
          <Row label="Swim speed">{v("swimSpeed")}</Row>
          <Row label="Transporting speed">{v("transportSpeed")}</Row>
          <div className="my-2 border-t border-ink-800" />
          <Row label="Experience ratio">{v("expRatio", "×")}</Row>
          <Row label="Max HP rate">{v("maxHpRate", "×")}</Row>
          <Row label="Damage taken">{v("receiveDamageRate", "×")}</Row>
          <Row label="Damage dealt">{v("inflictDamageRate", "×")}</Row>
          <Row label="Capture rate">{v("captureRate", "×")}</Row>
        </>
      )}
    </Card>
  );
}

function HowToBreed({ e, worldId, ownedSpecies }: { e: DexEntry; worldId: string; ownedSpecies: Set<string> }) {
  const { data: pairs } = useParents(e.code);
  const [all, setAll] = useState(false);
  const [mineOnly, setMineOnly] = useState(true);
  if (!pairs) return null;
  const own = (c: string) => ownedSpecies.has(c.toLowerCase());
  const filtered = pairs
    .filter((p) => !mineOnly || (own(p.a) && own(p.b)))
    .sort((x, y) => Number(own(y.a) && own(y.b)) - Number(own(x.a) && own(x.b)) || speciesLabel(x.a).localeCompare(speciesLabel(y.a)));
  const shown = all ? filtered : filtered.slice(0, 24);
  return (
    <Card>
      <SectionTitle
        right={
          <label className="flex items-center gap-1.5 text-xs text-ink-400">
            <input type="checkbox" checked={mineOnly} onChange={(ev) => setMineOnly(ev.target.checked)} className="accent-pal-500" />
            Only pairs you own both parents of
          </label>
        }
      >
        Parents that breed into {e.name} ({pairs.length})
      </SectionTitle>
      {pairs.length === 1 && pairs[0].a === pairs[0].b && (
        <div className="mb-2 text-sm text-ink-400">Only two {e.name} can breed another {e.name}.</div>
      )}
      <div className="grid grid-cols-1 gap-x-6 gap-y-1 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((p) => (
          <div key={p.a + p.b + (p.genders?.join() ?? "")} className="flex items-center gap-1.5 text-sm">
            <Parent code={p.a} worldId={worldId} owned={own(p.a)} gender={p.genders?.[0]} />
            <span className="text-ink-600">×</span>
            <Parent code={p.b} worldId={worldId} owned={own(p.b)} gender={p.genders?.[1]} />
          </div>
        ))}
      </div>
      {filtered.length === 0 && <div className="text-sm text-ink-400">You don't own both parents of any pair. Untick the box to see them all.</div>}
      {filtered.length > shown.length && (
        <button onClick={() => setAll(true)} className="mt-2 text-xs text-pal-400 hover:underline">
          Show all {filtered.length}
        </button>
      )}
      <div className="mt-2 text-xs text-ink-600">
        Parents you own are white; others are grey. For a chain with specific passives, use Breed this pal.
      </div>
    </Card>
  );
}

function Parent({ code, worldId, owned, gender }: { code: string; worldId: string; owned: boolean; gender?: string }) {
  return (
    <Link to={`/w/${worldId}/dex/${code}`} className={cx("truncate hover:text-pal-400", owned ? "text-ink-100" : "text-ink-600")}>
      {gender && <GenderIcon g={gender as "male" | "female"} />} {speciesLabel(code)}
    </Link>
  );
}
