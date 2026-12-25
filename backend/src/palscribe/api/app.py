"""Local HTTP API over the user's Palworld saves.

Run: uv run uvicorn palscribe.api.app:app --reload
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from contextlib import asynccontextmanager
from functools import lru_cache
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from pydantic import BaseModel, Field

from palscribe import chain_io
from palscribe.breeding.plan import BreedPlan, BreedRequest, to_plan
from palscribe.breeding.solver import SolveOptions, solve
from palscribe.breeding.supplies import Supplies, supplies, surgery_table
from palscribe.gamedata import gamedata
from palscribe.gamedata.encyclopedia import encyclopedia, parents
from palscribe.history import Changes, History, SnapshotSummary
from palscribe.store import DOCUMENTS, Store
from palscribe.model.extract import build_world, v
from palscribe.model.models import Egg, Pal, Player, World, WorldSummary
from palscribe.save.gvas import parse_gvas
from palscribe.save.loader import WorldCache
from palscribe.save.locate import WorldPath, all_worlds, default_save_root, find_worlds, standard_save_root
from palscribe.save.pick import pick_folder, pick_save_file
from palscribe.save.sav import read_sav
from palscribe.sharing import ShareError, Sharing
from palscribe.team import Team, TeamChain, TeamError

log = logging.getLogger(__name__)
WATCH_INTERVAL = 3.0  # seconds between save-folder checks


@asynccontextmanager
async def lifespan(_: FastAPI):
    stop = threading.Event()
    thread = threading.Thread(target=_watch, args=(stop,), name="palscribe-watch", daemon=True)
    thread.start()
    threading.Thread(target=_sharing.run, args=(stop,), name="palscribe-share", daemon=True).start()
    threading.Thread(target=_team.run, args=(stop,), name="palscribe-team", daemon=True).start()
    yield
    stop.set()


import os as _os
import sys as _sys

# The API docs are handy in development; the packaged exe doesn't serve them.
_FROZEN = getattr(_sys, "frozen", False)
app = FastAPI(
    title="PalScribe",
    version="0.1.3",
    lifespan=lifespan,
    docs_url=None if _FROZEN else "/docs",
    redoc_url=None,
    openapi_url=None if _FROZEN else "/openapi.json",
)

# --- Local-only security -------------------------------------------------------
# PalScribe listens on 127.0.0.1 only, but any web page open in the user's browser
# can still send requests to it. Three layers keep other sites out:
#   1. Host check: a DNS-rebinding page reaches us under its own host name; refuse it.
#   2. Origin check: refuse state-changing requests sent by another site (CSRF),
#      including bodiless POSTs that CORS alone doesn't stop.
#   3. Headers: a strict Content-Security-Policy (no inline or foreign scripts, so
#      injected wiki HTML can't run code), no framing, no MIME sniffing.
DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}  # Vite dev server
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
if _os.environ.get("PALSCRIBE_TESTING") == "1":
    _LOCAL_HOSTS.add("testserver")  # FastAPI's TestClient
CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",  # wiki pages and React use style attributes
        "img-src 'self' data: https://palworld.wiki.gg",
        "connect-src 'self'",
        "font-src 'self' data:",
        "object-src 'none'",
        "frame-src 'none'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
        "form-action 'none'",
    ]
)
_SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _host_name(host: str) -> str:
    host = host.strip().lower()
    if host.startswith("["):
        return host[: host.find("]") + 1]
    return host.rsplit(":", 1)[0] if ":" in host else host


@app.middleware("http")
async def local_only(request: Request, call_next):
    from fastapi.responses import JSONResponse

    host = request.headers.get("host", "")
    if _host_name(host) not in _LOCAL_HOSTS:
        return JSONResponse({"detail": "PalScribe only answers on 127.0.0.1"}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        site = request.headers.get("sec-fetch-site")
        same = origin is None or origin == f"http://{host}" or origin in DEV_ORIGINS
        if not same or site in ("cross-site", "same-site"):
            return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
    response = await call_next(request)
    for k, v in _SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(DEV_ORIGINS),
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
)

_cache = WorldCache()
_history = History()
_store = Store()
_sharing = Sharing(_store)
_team = Team(_sharing, _store)

# Live reload: the watcher thread appends (seq, event) here; /api/events streams them.
_events: list[tuple[int, dict]] = []
_events_lock = threading.Lock()


def _publish(event: dict) -> None:
    with _events_lock:
        seq = _events[-1][0] + 1 if _events else 1
        _events.append((seq, event))
        del _events[:-100]


def _build(raw) -> World:
    world = build_world(raw)
    try:
        _history.record(world)
    except Exception:  # noqa: BLE001 - history is a nice-to-have; never block the API
        log.exception("could not record history for %s", world.id)
    return world


def _watch(stop: threading.Event) -> None:
    """Poll save folders. When a world's save changes and stays put for one interval,
    re-parse it if it was opened before (which also snapshots it), then publish an event."""
    seen: dict[str, float] = {}
    pending: dict[str, float] = {}
    while not stop.wait(WATCH_INTERVAL):
        try:
            for w in all_worlds():
                mtime = w.mtime()
                if w.world_id not in seen:
                    seen[w.world_id] = mtime
                    continue
                if mtime == seen[w.world_id]:
                    continue
                if pending.get(w.world_id) != mtime:  # still being written; wait one more round
                    pending[w.world_id] = mtime
                    continue
                if _cache.is_loaded(w):
                    _cache.get(w, _build)
                seen[w.world_id] = mtime
                pending.pop(w.world_id, None)
                _publish({"type": "world_saved", "world_id": w.world_id, "saved_at": mtime})
        except Exception:  # noqa: BLE001 - a half-written save; try again next round
            log.debug("watch round failed", exc_info=True)


def _world_path(world_id: str) -> WorldPath:
    for w in all_worlds():
        if w.world_id == world_id:
            return w
    raise HTTPException(404, f"world {world_id} not found")


def _world(world_id: str) -> World:
    return _cache.get(_world_path(world_id), _build)


def _summary(w: WorldPath) -> WorldSummary:
    """Cheap summary from LevelMeta.sav only (no Level.sav parse)."""
    meta: dict = {}
    meta_file = w.path / "LevelMeta.sav"
    if meta_file.is_file():
        try:
            meta = v(parse_gvas(read_sav(meta_file))["properties"].get("SaveData")) or {}
        except Exception:  # noqa: BLE001 - a broken meta file shouldn't hide the world
            meta = {}
    return WorldSummary(
        id=w.world_id,
        steam_id=w.steam_id,
        name=v(meta.get("WorldName")),
        host_name=v(meta.get("HostPlayerName")),
        host_level=v(meta.get("HostPlayerLevel")),
        in_game_day=v(meta.get("InGameDay")),
        last_saved=datetime.fromtimestamp(w.mtime(), tz=timezone.utc),
        shared=w.shared,
    )


@app.get("/api/worlds", response_model=list[WorldSummary])
def list_worlds() -> list[WorldSummary]:
    return [_summary(w) for w in all_worlds()]


@app.get("/api/worlds/{world_id}", response_model=World, response_model_exclude={"pals", "eggs", "items"})
def get_world(world_id: str) -> World:
    return _world(world_id)


@app.get("/api/worlds/{world_id}/players", response_model=list[Player])
def list_players(world_id: str) -> list[Player]:
    return _world(world_id).players


@app.get("/api/worlds/{world_id}/players/{uid}", response_model=Player)
def get_player(world_id: str, uid: str) -> Player:
    for p in _world(world_id).players:
        if p.uid == uid:
            return p
    raise HTTPException(404, f"player {uid} not found")


SortKey = Literal["level", "species", "owned_at", "iv_total", "passive_count"]


@app.get("/api/worlds/{world_id}/pals", response_model=list[Pal])
def list_pals(
    world_id: str,
    owner: str | None = Query(None, description="owner player uid"),
    species: str | None = Query(None, description="species code or English name, case-insensitive (alpha included)"),
    passive: list[str] = Query([], description="must have all of these passives"),
    location: str | None = Query(None, description="party | palbox | base | dps | global | other"),
    alpha: bool | None = None,
    lucky: bool | None = None,
    gender: Literal["male", "female"] | None = None,
    min_level: int = 0,
    sort: SortKey = "level",
    desc: bool = True,
    limit: int = Query(5000, ge=1, le=20000),
) -> list[Pal]:
    pals = _world(world_id).pals
    wanted = set(passive)
    found = gamedata().lookup_species(species)
    sp = (found.code if found else species).lower() if species else None

    def keep(p: Pal) -> bool:
        return (
            (owner is None or p.owner_uid == owner)
            and (sp is None or p.species.lower() == sp)
            and wanted <= set(p.passives)
            and (location is None or p.location.kind == location)
            and (alpha is None or p.is_alpha == alpha)
            and (lucky is None or p.is_lucky == lucky)
            and (gender is None or p.gender == gender)
            and p.level >= min_level
        )

    sort_key = {
        "level": lambda p: p.level,
        "species": lambda p: p.species,
        "owned_at": lambda p: p.owned_at or datetime.min.replace(tzinfo=timezone.utc),
        "iv_total": lambda p: p.ivs.hp + p.ivs.attack + p.ivs.defense,
        "passive_count": lambda p: len(p.passives),
    }[sort]
    return sorted(filter(keep, pals), key=sort_key, reverse=desc)[:limit]


@app.get("/api/worlds/{world_id}/pals/{instance_id}", response_model=Pal)
def get_pal(world_id: str, instance_id: str) -> Pal:
    for p in _world(world_id).pals:
        if p.instance_id == instance_id:
            return p
    raise HTTPException(404, f"pal {instance_id} not found")


@app.get("/api/worlds/{world_id}/eggs", response_model=list[Egg])
def list_eggs(world_id: str) -> list[Egg]:
    """Eggs anywhere in the world. Bred eggs include the hatchling's passives and IVs."""
    return _world(world_id).eggs


@app.get("/api/gamedata")
def get_gamedata() -> dict:
    """Display names and breeding data for species, passives and moves."""
    gd = gamedata()
    return {
        "species": [
            {
                "code": s.code,
                "name": s.name,
                "dex": s.dex,
                "variant": s.variant,
                "breeding_power": s.breeding_power,
                "male_probability": s.male_probability,
                "wild": s.wild,
                "rarity": s.rarity,
                "work": s.work,
            }
            for s in gd.species
        ],
        "passives": [
            {
                "code": p.code,
                "name": p.name,
                "rank": p.rank,
                "description": p.description,
                "standard": p.standard,
                "surgery_cost": p.surgery_cost,
                "surgery_item": p.surgery_item,
            }
            for p in gd.passives.values()
        ],
        "moves": [
            {"code": m["code"], "name": m["name"], "element": m.get("element")} for m in gd.moves.values()
        ],
    }


@app.post("/api/worlds/{world_id}/breeding/solve", response_model=BreedPlan)
def solve_breeding(world_id: str, req: BreedRequest) -> BreedPlan:
    gd = gamedata()
    target = gd.lookup_species(req.target)
    if target is None:
        raise HTTPException(400, f"unknown species {req.target!r}")
    unknown = [p for p in req.passives if gd.find_passive(p) is None]
    if unknown:
        raise HTTPException(400, f"unknown passives: {', '.join(unknown)}")
    wanted = [gd.find_passive(p).code for p in req.passives]  # type: ignore[union-attr]

    owners = req.owners if req.owners is not None else ([req.owner] if req.owner else None)
    allowed = None if owners is None else {o.lower() for o in owners}

    def usable(p: Pal) -> bool:
        if p.location.kind == "base":
            return req.include_base
        return allowed is None or (p.owner_uid or "").lower() in allowed

    world = _world(world_id)
    pals = [p for p in world.pals if usable(p)]
    if req.include_eggs:
        pals += [e.hatchling for e in world.eggs if e.hatchling]
    table = surgery_table(wanted, supplies(world, allowed, gd), gd) if req.use_surgery else None
    options = SolveOptions(
        allow_wild=req.allow_wild, max_final_junk=req.max_final_junk, max_depth=req.max_depth,
        use_reversers=req.use_reversers, surgery=table, max_gold=req.max_gold,
    )
    result = solve(pals, target.code, wanted, gd, options)
    return to_plan(result, target.code, wanted, gd)


@app.get("/api/worlds/{world_id}/breeding/supplies", response_model=Supplies)
def breeding_supplies(world_id: str, owners: str | None = None) -> Supplies:
    """Gold, gender reversers and surgery implants the chosen players can use.

    `owners`: comma-separated player uids; omitted = everyone's.
    """
    allowed = None if owners is None else {o.strip().lower() for o in owners.split(",") if o.strip()}
    return supplies(_world(world_id), allowed, gamedata())


@app.get("/api/events")
async def events(request: Request) -> StreamingResponse:
    """Server-sent events: `world_saved` whenever the game writes a save."""

    async def stream():
        with _events_lock:
            last = _events[-1][0] if _events else 0
        idle = 0.0
        yield "retry: 3000\n\n"
        while not await request.is_disconnected():
            with _events_lock:
                fresh = [(seq, e) for seq, e in _events if seq > last]
            for seq, e in fresh:
                last = seq
                yield f"data: {json.dumps(e)}\n\n"
            idle = 0.0 if fresh else idle + 1
            if idle >= 15:
                idle = 0.0
                yield ": keep-alive\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/api/worlds/{world_id}/history", response_model=list[SnapshotSummary])
def get_history(world_id: str) -> list[SnapshotSummary]:
    """One point per save PalScribe has seen (it records while running)."""
    _world(world_id)  # make sure the current save is recorded
    return _history.snapshots(world_id)


@app.get("/api/worlds/{world_id}/history/changes", response_model=Changes | None)
def get_changes(world_id: str, since: int | None = None, until: int | None = None) -> Changes | None:
    """New, released and levelled pals between two snapshots (default: the last two)."""
    _world(world_id)
    return _history.changes(world_id, since, until)


@app.get("/api/store/{name}")
def get_document(name: str) -> object:
    """A saved UI document (`chains` or `passive_sets`); null if never saved."""
    if name not in DOCUMENTS:
        raise HTTPException(404, f"unknown document {name!r}")
    try:
        return _store.get(name)
    except KeyError:
        raise HTTPException(404, f"unknown document {name!r}") from None


@app.put("/api/store/{name}")
def put_document(name: str, value: object = Body(...)) -> dict:
    if name not in DOCUMENTS:
        raise HTTPException(404, f"unknown document {name!r}")
    try:
        _store.put(name, value)
    except KeyError:
        raise HTTPException(404, f"unknown document {name!r}") from None
    return {"ok": True}




# --- Encyclopedia and wiki --------------------------------------------------

WIKI = "https://palworld.wiki.gg"


@app.get("/api/encyclopedia")
def get_encyclopedia() -> list[dict]:
    """Reference data for every pal (wiki data joined with the breeding species list)."""
    return encyclopedia()


@app.get("/api/encyclopedia/{code}/parents")
def get_parents(code: str) -> list[dict]:
    """Every species pair that breeds into this pal."""
    return parents(code)


@app.get("/api/wiki/search")
def wiki_search(q: str = Query(..., min_length=1, max_length=100)) -> list[dict]:
    """Title suggestions from the Palworld Wiki. Needs internet."""
    import urllib.parse
    import urllib.request

    url = f"{WIKI}/api.php?" + urllib.parse.urlencode(
        {"action": "opensearch", "search": q, "limit": "10", "namespace": "0", "format": "json"}
    )
    req = urllib.request.Request(url, headers={"User-Agent": "PalScribe/0.1 (local Palworld companion app)"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            _, titles, _, urls = json.load(r)
    except Exception as e:  # noqa: BLE001 - offline, DNS, wiki down
        raise HTTPException(502, f"Couldn't reach the Palworld Wiki: {e}") from None
    return [{"title": t, "url": u} for t, u in zip(titles, urls)]


def _wiki_get(params: dict) -> dict:
    import urllib.parse
    import urllib.request

    req = urllib.request.Request(
        f"{WIKI}/api.php?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"}),
        headers={"User-Agent": "PalScribe/0.1 (local Palworld companion app)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)
    except Exception as e:  # noqa: BLE001 - offline, DNS, wiki down
        raise HTTPException(502, f"Couldn't reach the Palworld Wiki: {e}") from None


def _clean_wiki_html(html: str) -> str:
    """The wiki can't be framed (X-Frame-Options), so its parsed HTML is shown in the app.
    Strip anything executable and make links and images absolute."""
    import re

    html = re.sub(r"(?is)<(script|style|iframe|object|embed|form)\b.*?</\1\s*>", "", html)
    html = re.sub(r"(?is)<(script|iframe|object|embed|link|meta|base)\b[^>]*/?>", "", html)
    # Event handlers, however they're separated from the tag name (space, slash, newline).
    html = re.sub(r"(?i)[\s/]on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", " ", html)

    def _safe_url(m: re.Match) -> str:
        import html as htmllib

        value = htmllib.unescape(m.group(3))
        plain = re.sub(r"[\x00-\x20]", "", value).lower()
        if ":" in plain.split("/", 1)[0] and not plain.startswith(("http:", "https:", "mailto:")):
            return f'{m.group(1)}="#"'  # javascript:, data:, vbscript:, entity-encoded variants...
        return m.group(0)

    html = re.sub(r"(?i)\b(href|src|xlink:href|action|formaction)\s*=\s*([\"'])(.*?)\2", _safe_url, html)
    html = re.sub(r'(?i)(src|srcset)="/', f'\\1="{WIKI}/', html)
    html = re.sub(r'(?i),\s*/images/', f", {WIKI}/images/", html)  # extra srcset entries
    return html


@lru_cache(maxsize=64)
def _wiki_page(title: str) -> dict:
    data = _wiki_get(
        {"action": "parse", "page": title, "prop": "text|displaytitle", "redirects": "1", "disableeditsection": "1", "disabletoc": "1"}
    )
    if "error" in data:
        raise HTTPException(404, data["error"].get("info", "Page not found"))
    parse = data["parse"]
    return {
        "title": parse["title"],
        "html": _clean_wiki_html(parse["text"]),
        "url": f"{WIKI}/wiki/{parse['title'].replace(' ', '_')}",
    }


@app.get("/api/wiki/page")
def wiki_page(title: str = Query(..., min_length=1, max_length=200)) -> dict:
    """A wiki page's content as cleaned HTML. Needs internet."""
    return _wiki_page(title.replace("_", " ").strip())


# --- Settings: where to look for saves ------------------------------------


class SaveFolder(BaseModel):
    save_root: str  # folder being read now
    standard_root: str  # where Steam Palworld saves on this PC
    custom: bool  # chosen by the user in the app
    from_env: bool  # forced by PALSCRIBE_SAVE_ROOT (can't be changed in the app)
    worlds: int


class SaveFolderChoice(BaseModel):
    path: str | None  # None goes back to the standard folder


def _save_folder() -> SaveFolder:
    import os

    root = default_save_root()
    return SaveFolder(
        save_root=str(root),
        standard_root=str(standard_save_root()),
        custom=bool((_store.get("settings") or {}).get("save_root")),
        from_env=bool(os.environ.get("PALSCRIBE_SAVE_ROOT")),
        worlds=len(find_worlds(root)),
    )


@app.get("/api/settings/save-folder", response_model=SaveFolder)
def get_save_folder() -> SaveFolder:
    return _save_folder()


@app.put("/api/settings/save-folder", response_model=SaveFolder)
def set_save_folder(choice: SaveFolderChoice) -> SaveFolder:
    settings = _store.get("settings") or {}
    if choice.path:
        folder = Path(choice.path.strip().strip('"')).expanduser()
        if not folder.is_dir():
            raise HTTPException(400, f"That folder doesn't exist: {folder}")
        if not find_worlds(folder):
            raise HTTPException(
                400,
                "No Palworld worlds found there. Pick the SaveGames folder, or a folder with Level.sav inside.",
            )
        settings["save_root"] = str(folder)
    else:
        settings.pop("save_root", None)
    _store.put("settings", settings)
    return _save_folder()


@app.post("/api/settings/save-folder/pick")
def pick_save_folder() -> dict:
    """Open a folder dialog on this PC and return the chosen path (not saved yet)."""
    return {"path": pick_folder(str(default_save_root()))}


# --- Exporting and importing breeding chains (see palscribe.chain_io) -------------


class ChainExportIn(BaseModel):
    world: chain_io.ChainWorld
    chains: list[chain_io.ExportChain]
    to_file: bool = False  # also ask where to save a .json file


class ChainExportOut(BaseModel):
    code: str
    json_text: str
    file: str | None = None  # where the file went
    cancelled: bool = False  # the save dialog was closed


class ChainImportIn(BaseModel):
    text: str = Field(max_length=chain_io.MAX_TEXT + 1024)


@app.post("/api/chains/export", response_model=ChainExportOut)
def export_chains(req: ChainExportIn) -> ChainExportOut:
    try:
        f = chain_io.build_file(req.world, req.chains, app.version)
    except chain_io.ChainIOError as e:
        raise HTTPException(400, str(e)) from None
    out = ChainExportOut(code=chain_io.to_code(f), json_text=chain_io.to_json(f))
    if req.to_file:
        path = pick_save_file(chain_io.file_name(req.world.name))
        if not path:
            out.cancelled = True
            return out
        target = Path(path)
        if target.suffix.lower() != ".json":
            target = target.with_name(target.name + ".json")
        try:
            target.write_text(out.json_text, encoding="utf-8")
        except OSError as e:
            raise HTTPException(400, f"Couldn't save the file: {e.strerror or e}") from None
        out.file = str(target)
    return out


@app.post("/api/chains/import", response_model=chain_io.ChainFile)
def import_chains(req: ChainImportIn) -> chain_io.ChainFile:
    """Check a pasted code or a file's text; returns the chains to add (nothing is saved here)."""
    try:
        return chain_io.parse(req.text, gamedata())
    except chain_io.ChainIOError as e:
        raise HTTPException(400, str(e)) from None


# --- Team chains: chains shared by everyone in a shared world (see palscribe.team) --


class TeamPlayerIn(BaseModel):
    uid: str = Field(max_length=64)
    name: str = Field(max_length=64)


class TeamChainIn(TeamChain):
    id: str = Field(max_length=40)


class TeamTickIn(BaseModel):
    step: int
    done: bool


def _team_call(fn, *args):
    try:
        fn(*args)
    except TeamError as e:
        raise HTTPException(400, str(e)) from None


@app.get("/api/worlds/{world_id}/team")
def team_state(world_id: str) -> dict:
    return _team.state(world_id)


@app.put("/api/worlds/{world_id}/team/me")
def team_set_player(world_id: str, p: TeamPlayerIn) -> dict:
    _team_call(_team.set_player, world_id, p.uid, p.name)
    return _team.state(world_id)


@app.post("/api/worlds/{world_id}/team/chains")
def team_share_chain(world_id: str, c: TeamChainIn) -> dict:
    _team_call(_team.share_chain, world_id, c.id, TeamChain.model_validate(c.model_dump(exclude={"id"})))
    return _team.state(world_id)


@app.delete("/api/worlds/{world_id}/team/chains/{chain_id}")
def team_unshare_chain(world_id: str, chain_id: str) -> dict:
    _team_call(_team.unshare_chain, world_id, chain_id)
    return _team.state(world_id)


@app.put("/api/worlds/{world_id}/team/chains/{chain_id}/ticks")
def team_tick(world_id: str, chain_id: str, t: TeamTickIn) -> dict:
    _team_call(_team.set_tick, world_id, chain_id, t.step, t.done)
    return _team.state(world_id)


# --- Sharing worlds with friends (see palscribe.sharing and relay/) ---------------


class RelaySettings(BaseModel):
    url: str | None  # None turns sharing off
    upload_key: str | None = None


class RelaySetup(BaseModel):
    token: str  # Cloudflare API token; used once, never stored


class ShareCodeIn(BaseModel):
    code: str


def _share_call(fn, *args):
    try:
        return fn(*args)
    except ShareError as e:
        raise HTTPException(400, str(e)) from None


@app.get("/api/sharing")
def sharing_status() -> dict:
    from palscribe.relay_setup import TOKEN_URL

    return {**_sharing.status(), "token_url": TOKEN_URL}


@app.post("/api/sharing/relay/setup")
def setup_relay(body: RelaySetup) -> dict:
    """Deploy the relay Worker to the host's own Cloudflare account."""
    _share_call(_sharing.setup_relay, body.token)
    return sharing_status()


@app.put("/api/sharing/relay")
def set_relay(body: RelaySettings) -> dict:
    _share_call(_sharing.set_relay, body.url, body.upload_key)
    return _sharing.status()


@app.post("/api/sharing/worlds/{world_id}")
def share_world(world_id: str) -> dict:
    w = _world_path(world_id)
    if w.shared:
        raise HTTPException(400, "This world was shared with you; only its host can share it")
    _share_call(_sharing.share, world_id)
    return _sharing.status()


@app.delete("/api/sharing/worlds/{world_id}")
def unshare_world(world_id: str) -> dict:
    _sharing.unshare(world_id)
    return _sharing.status()


@app.post("/api/sharing/subscriptions")
def add_subscription(body: ShareCodeIn) -> dict:
    _share_call(_sharing.subscribe, body.code)
    return _sharing.status()


@app.delete("/api/sharing/subscriptions/{room}")
def remove_subscription(room: str) -> dict:
    _sharing.unsubscribe(room)
    return _sharing.status()


# --- The built web UI ------------------------------------------------------
# The desktop build (and `uv run palscribe` after `npm run build`) serves the UI
# from the same server, so the app is one program on one port. In development,
# Vite serves the UI on :5173 instead and this does nothing.


def _ui_dir() -> Path | None:
    import os
    import sys

    candidates = [
        os.environ.get("PALSCRIBE_UI_DIR"),
        getattr(sys, "_MEIPASS", None) and Path(sys._MEIPASS) / "ui",  # inside the packaged exe
        Path(__file__).resolve().parents[4] / "frontend" / "dist",  # repo checkout
    ]
    for c in candidates:
        if c and (Path(c) / "index.html").is_file():
            return Path(c)
    return None


_UI = _ui_dir()

if _UI:

    @app.get("/{path:path}", include_in_schema=False)
    def ui(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        file = (_UI / path).resolve()
        if path and file.is_file() and file.is_relative_to(_UI.resolve()):
            # Built assets have content hashes in their names, so they can be cached for good.
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        # index.html must be revalidated, or an updated exe keeps showing the old UI.
        return FileResponse(_UI / "index.html", headers={"Cache-Control": "no-cache"})  # client routes like /w/<id>/pals
