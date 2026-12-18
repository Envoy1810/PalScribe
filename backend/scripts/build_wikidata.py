"""Download pal reference data from the Palworld Wiki (palworld.wiki.gg) into
src/palscribe/gamedata/data/wiki_pals.json.

The wiki keeps its pal infobox data in Cargo tables, so a few paged queries
fetch everything: basics, elements, partner skill (with per-level values),
work suitability, skills and stats (normal and alpha).

Wiki content is CC BY-SA 4.0; the output file stays under that licence and
WIKI-LICENSE.txt records the source. Rerun after a game patch:

    uv run python scripts/build_wikidata.py
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

API = "https://palworld.wiki.gg/api.php"
UA = "PalScribe-data-build/0.1 (local Palworld save tool; one-off data download)"
OUT = Path(__file__).resolve().parents[1] / "src" / "palscribe" / "gamedata" / "data"


def cargo(table: str, fields: list[str], where: str | None = None) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        params = {
            "action": "cargoquery",
            "format": "json",
            "tables": table,
            "fields": ",".join(fields),
            "limit": "500",
            "offset": str(offset),
        }
        if where:
            params["where"] = where
        req = urllib.request.Request(f"{API}?{urllib.parse.urlencode(params)}", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
        if "error" in data:
            raise RuntimeError(f"{table}: {data['error']}")
        page = [x["title"] for x in data["cargoquery"]]
        rows += page
        time.sleep(0.5)  # be polite
        if len(page) < 500:
            return rows
        offset += 500


def clean(text: str | None) -> str:
    """Wikitext to plain text: [[a|b]] -> b, {{i|Dark}} -> Dark, <br> -> newline."""
    if not text:
        return ""
    t = re.sub(r"<br\s*/?>", "\n", text)
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\{\{\s*[iI](?:con)?\s*\|([^|}]*)(?:\|[^}]*)?\}\}", r"\1", t)
    t = re.sub(r"\{\{[^}]*\}\}", "", t)
    t = re.sub(r"'''?", "", t)
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"[ \t]+", " ", t).strip()


def num(v: str | None):
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except ValueError:
        return v
    return int(f) if f.is_integer() else f


def main() -> None:
    print("downloading from", API)
    pals = cargo("Pal", ["palName", "paldeckNumber", "palSize", "partnerSkill", "palGear", "hungerRate", "isNocturnal", "sellPrice", "internalName"])
    stats = cargo("PalStat", ["palName", "palVariant", "baseHp", "baseAttack", "baseDefense", "baseWorkSpeed", "trustHp", "trustAttack", "trustDefense", "trustWorkSpeed", "stamina", "slowWalkSpeed", "walkSpeed", "runSpeed", "rideSprintSpeed", "transportSpeed", "swimSpeed", "swimDashSpeed", "expRatio", "maxHpRate", "receiveDamageRate", "inflictDamageRate", "captureRate"])
    elements = cargo("PalElement", ["palName", "element"])
    partner = cargo("PalPartnerSkill", ["palName", "partnerSkill", "description", "type"])
    scale = cargo("PalPartnerSkillScale", ["partnerSkill", "effectType", "effectValue", "level", "target"])
    work = cargo("PalWorkSuitability", ["palName", "workType", "level"])
    actives = cargo("PalActiveSkill", ["palName", "activeSkillName", "level"])
    passives = cargo("PalPassiveSkill", ["palName", "passiveSkillName"])
    skills = cargo("ActiveSkill", ["activeSkillName", "element", "power", "cooldownTime"])
    breeding = cargo("PalBreeding", ["palName", "palEgg"])

    skill_info = {s["activeSkillName"]: s for s in skills}
    by = lambda rows, key="palName": {r[key]: r for r in rows}  # noqa: E731
    partner_by = by(partner)
    egg_by = by(breeding)

    # Partner skill scaling: one row per (effect, level 0-4); group into effects with 5 values.
    scale_by: dict[str, dict[tuple[str, str], dict]] = {}
    for r in scale:
        effects = scale_by.setdefault(r["partnerSkill"], {})
        e = effects.setdefault((r["effectType"], r["target"]), {"effect": r["effectType"], "target": r["target"], "values": [None] * 5})
        lvl = int(r["level"] or 0)
        if 0 <= lvl < 5:
            e["values"][lvl] = clean(r["effectValue"])

    out = {}
    for p in pals:
        code = (p.get("internalName") or "").strip()
        name = p["palName"]
        if not code:
            continue
        st = {s["palVariant"].lower(): s for s in stats if s["palName"] == name}
        ps = partner_by.get(name, {})
        skill_name = clean(ps.get("partnerSkill") or p.get("partnerSkill"))

        def stat_block(s):
            if not s:
                return None
            return {k: num(v) for k, v in s.items() if k not in ("palName", "palVariant")}

        out[code.lower()] = {
            "code": code,
            "name": name,
            "no": p.get("paldeckNumber") or "",
            "size": p.get("palSize") or "",
            "elements": [e["element"] for e in elements if e["palName"] == name],
            "nocturnal": p.get("isNocturnal") == "1",
            "hunger": num(p.get("hungerRate")),
            "sell_price": num(p.get("sellPrice")),
            "gear": clean(p.get("palGear")),
            "egg": egg_by.get(name, {}).get("palEgg") or "",
            "partner": {
                "name": skill_name,
                "description": clean(ps.get("description")),
                "type": ps.get("type") or "",
                "scale": list(scale_by.get(skill_name, {}).values()),
            },
            "work": {w["workType"]: int(w["level"] or 0) for w in work if w["palName"] == name and int(w["level"] or 0) > 0},
            "passives": [x["passiveSkillName"] for x in passives if x["palName"] == name],
            "active": sorted(
                (
                    {
                        "name": a["activeSkillName"],
                        "level": int(a["level"] or 0),
                        "element": skill_info.get(a["activeSkillName"], {}).get("element") or "",
                        "power": num(skill_info.get(a["activeSkillName"], {}).get("power")),
                        "cooldown": num(skill_info.get(a["activeSkillName"], {}).get("cooldownTime")),
                    }
                    for a in actives
                    if a["palName"] == name
                ),
                key=lambda a: a["level"],
            ),
            "stats": stat_block(st.get("normal")),
            "alpha_stats": stat_block(st.get("alpha")),
            "wiki_page": name.replace(" ", "_"),
        }

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "wiki_pals.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (OUT / "WIKI-LICENSE.txt").write_text(
        "wiki_pals.json is derived from the Palworld Wiki (https://palworld.wiki.gg/),\n"
        "downloaded through its Cargo API on " + date.today().isoformat() + " by scripts/build_wikidata.py.\n\n"
        "Wiki content is licensed under the Creative Commons Attribution-ShareAlike 4.0\n"
        "International licence (https://creativecommons.org/licenses/by-sa/4.0/).\n"
        "This file is an adaptation and is shared under the same licence.\n"
        "Palworld and its data are (c) Pocketpair, Inc.\n",
        encoding="utf-8",
    )
    with_scale = sum(1 for v in out.values() if v["partner"]["scale"])
    print(f"{len(out)} pals, {with_scale} with per-level partner skill values -> {OUT / 'wiki_pals.json'}")


if __name__ == "__main__":
    sys.exit(main())
