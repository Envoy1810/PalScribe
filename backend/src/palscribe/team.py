"""Team chains: breeding chains shared by everyone playing one shared world.

Built on world sharing (palscribe.sharing): the share code already gives every player
the relay, the room and the AES key. From the key, each player's PalScribe derives a
*team key* (HKDF, so it reveals nothing about the AES key). The host registers a
SHA-256 hash of it with the relay ("team lock"), and the relay then accepts writes from
anyone who has the share code, without ever being able to read them.

Each player writes only their own record (`team/<member>` on the relay), encrypted with
the share key: their player name, the chains they share, and the steps they ticked by
hand. Everyone reads all records and merges them, so two players editing at once never
overwrite each other. For each step the newest tick or untick wins. Ticks that come
from the save need no syncing: everyone sees the same save.

Records from other players are untrusted: size caps, strict models, and the same plan
checks as imported chains (palscribe.chain_io).
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import BaseModel, Field, ValidationError

from palscribe import chain_io
from palscribe.breeding.plan import BreedPlan
from palscribe.gamedata import GameData, gamedata
from palscribe.sharing import ROOM_RE, ShareCode, ShareError, Sharing, _request, _unb64
from palscribe.store import Store

log = logging.getLogger(__name__)

POLL_EVERY = 30.0  # seconds between checks of the team's version
REFRESH_EVERY = 300.0  # full re-read even without a version change (KV can lag at the edge)
PUSH_DELAY = 3.0  # batch quick clicks into one write (relay free tier: 1,000 writes a day)
RELAY_CHECK_EVERY = 3600.0
MAX_RECORD = 256 * 1024
MAX_CHAINS = 30  # shared by one player
MAX_TICKS = 2000
MEMBER_RE = re.compile(r"^[A-Za-z0-9_-]{8,32}$")
CHAIN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,40}$")
MAGIC = b"PST1"


class TeamError(Exception):
    """Something the user can act on."""


# --- keys and records ---------------------------------------------------------------


def team_key(share: ShareCode) -> str:
    """The write key for the room's team records: derived from the share key, one-way."""
    raw = HKDF(algorithm=hashes.SHA256(), length=32, salt=share.room.encode(), info=b"palscribe team write v1").derive(share.key)
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def lock_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _aad(room: str, member: str) -> bytes:
    # Bound to the slot, so a record can't be replayed as someone else's.
    return f"{room}/team/{member}".encode()


def seal(record: dict, key: bytes, room: str, member: str) -> bytes:
    nonce = os.urandom(12)
    data = json.dumps(record, separators=(",", ":")).encode()
    return MAGIC + nonce + AESGCM(key).encrypt(nonce, data, _aad(room, member))


def unseal(blob: bytes, key: bytes, room: str, member: str) -> dict:
    if not blob.startswith(MAGIC) or len(blob) < 32 or len(blob) > MAX_RECORD:
        raise TeamError("not a team record")
    try:
        data = AESGCM(key).decrypt(blob[4:16], blob[16:], _aad(room, member))
    except Exception:  # noqa: BLE001 - InvalidTag
        raise TeamError("team record doesn't decrypt") from None
    return json.loads(data)


class TeamPlayer(BaseModel):
    uid: str = Field("", max_length=64)
    name: str = Field("", max_length=64)


class TeamChain(BaseModel):
    plan: BreedPlan
    query: str = Field("", max_length=2000)
    saved_at: str = Field("", max_length=40)
    baseline: dict[str, list[str]] = Field(default_factory=dict)
    shared_at: float = 0


class TeamRecord(BaseModel):
    v: int = 1
    player: TeamPlayer = TeamPlayer()
    updated: float = 0
    chains: dict[str, TeamChain] = Field(default_factory=dict)
    ticks: dict[str, dict[str, tuple[bool, float]]] = Field(default_factory=dict)  # chain -> step -> (done, when)


def check_record(raw: Any, gd: GameData) -> TeamRecord:
    """A record from another player: everything checked, anything odd dropped or refused."""
    rec = TeamRecord.model_validate(raw)
    if len(rec.chains) > MAX_CHAINS or sum(len(t) for t in rec.ticks.values()) > MAX_TICKS:
        raise TeamError("team record too big")
    for cid, c in list(rec.chains.items()):
        if not CHAIN_ID_RE.match(cid):
            raise TeamError("bad chain id")
        try:
            chain_io.check_plan(c.plan, gd)
        except chain_io.ChainIOError:
            del rec.chains[cid]  # one bad chain doesn't hide the rest
            continue
        c.query = chain_io.clean_query(c.query)
        steps = {str(s.number) for s in c.plan.steps}
        c.baseline = {k: [i[:64] for i in v[:200]] for k, v in c.baseline.items() if k in steps}
    for cid, t in list(rec.ticks.items()):
        if not CHAIN_ID_RE.match(cid):
            del rec.ticks[cid]
            continue
        rec.ticks[cid] = {k: v for k, v in t.items() if k.isdigit() and len(k) <= 3}
    return rec


# --- the service ----------------------------------------------------------------------


def _now() -> float:
    return time.time()


class Team:
    """Keeps this PC's team record pushed and everyone else's pulled, per shared world.

    State (store document "team", never served as-is):
      {world_id: {"member", "record", "dirty", "pushed_at", "room", "lock_room",
                  "remote": {"version", "fetched_at", "members": {member: record}},
                  "relay_version", "relay_checked", "status", "error"}}
    """

    def __init__(self, sharing: Sharing, store: Store | None = None):
        self.sharing = sharing
        self.store = store or sharing.store
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._polled: dict[str, float] = {}

    # state helpers
    def _doc(self) -> dict[str, Any]:
        return self.store.get("team") or {}

    def _save(self, doc: dict) -> None:
        self.store.put("team", doc)

    def _entry(self, doc: dict, world_id: str) -> dict:
        e = doc.setdefault(world_id, {})
        e.setdefault("member", secrets.token_urlsafe(12))
        e.setdefault("record", TeamRecord().model_dump())
        return e

    def link(self, world_id: str) -> tuple[ShareCode, str | None] | None:
        """The share this world's team lives in, and the upload key if this PC is the host."""
        d = self.sharing._sharing()
        entry = d["worlds"].get(world_id)
        if entry and d["relay"]:
            return ShareCode(entry["url"], entry["room"], _unb64(entry["key"])), d["relay"]["upload_key"]
        for room, s in self.sharing._subs().items():
            if s.get("world_id") == world_id and ROOM_RE.match(room):
                return ShareCode(s["url"], room, _unb64(s["key"])), None
        return None

    # --- what the UI calls
    def state(self, world_id: str) -> dict:
        link = self.link(world_id)
        if link is None:
            return {"status": "off"}
        share, upload_key = link
        with self._lock:
            doc = self._doc()
            new = world_id not in doc
            e = self._entry(doc, world_id)
            if new:
                self._save(doc)
                self._wake.set()
        rec = TeamRecord.model_validate(e["record"])
        remote = e.get("remote") or {}
        members: dict[str, TeamRecord] = {}
        if remote.get("room") == share.room:
            for mid, r in (remote.get("members") or {}).items():
                if mid != e["member"]:
                    members[mid] = TeamRecord.model_validate(r)
        members[e["member"]] = rec  # my own edits show at once

        chains: list[dict] = []
        seen: set[str] = set()
        for mid, r in sorted(members.items(), key=lambda kv: (kv[0] != e["member"], kv[0])):
            for cid, c in r.chains.items():
                if cid in seen:
                    continue
                seen.add(cid)
                chains.append({
                    "id": cid,
                    "mine": mid == e["member"],
                    "owner": r.player.name or "Someone",
                    "plan": c.plan.model_dump(mode="json"),
                    "query": c.query,
                    "saved_at": c.saved_at,
                    "baseline": c.baseline,
                    "shared_at": c.shared_at,
                    "ticks": {},
                })
        by_id = {c["id"]: c for c in chains}
        for mid, r in members.items():
            for cid, t in r.ticks.items():
                c = by_id.get(cid)
                if not c:
                    continue
                for step, (done, at) in t.items():
                    cur = c["ticks"].get(step)
                    if cur is None or at > cur["at"]:
                        c["ticks"][step] = {"done": done, "at": at, "by": r.player.name or "Someone", "mine": mid == e["member"]}
        return {
            "status": e.get("status") or "connecting",
            "error": e.get("error"),
            "host": upload_key is not None,
            "me": rec.player.model_dump() if rec.player.uid else None,
            "members": [
                {"name": r.player.name or "Someone", "me": mid == e["member"], "updated": r.updated}
                for mid, r in members.items()
                if r.player.uid or mid == e["member"]
            ],
            "chains": chains,
        }

    def _edit(self, world_id: str, fn) -> None:
        if self.link(world_id) is None:
            raise TeamError("This world isn't shared, so it has no team")
        with self._lock:
            doc = self._doc()
            e = self._entry(doc, world_id)
            rec = TeamRecord.model_validate(e["record"])
            fn(rec)
            rec.updated = _now()
            e["record"] = rec.model_dump(mode="json")
            e["dirty"] = True
            self._save(doc)
        self._wake.set()

    def set_player(self, world_id: str, uid: str, name: str) -> None:
        def f(rec: TeamRecord) -> None:
            rec.player = TeamPlayer(uid=uid[:64], name=name[:64])

        self._edit(world_id, f)

    def share_chain(self, world_id: str, cid: str, chain: TeamChain) -> None:
        if not CHAIN_ID_RE.match(cid):
            raise TeamError("Bad chain id")
        chain.plan = chain_io.slim_plan(chain.plan)  # what a step card shows, as in exports
        try:
            chain_io.check_plan(chain.plan, gamedata())
        except chain_io.ChainIOError as e:
            raise TeamError(str(e)) from None

        def f(rec: TeamRecord) -> None:
            if not rec.player.uid:
                raise TeamError("Pick which player you are first")
            if cid not in rec.chains and len(rec.chains) >= MAX_CHAINS:
                raise TeamError(f"You can share at most {MAX_CHAINS} chains")
            chain.shared_at = _now()
            rec.chains[cid] = chain

        self._edit(world_id, f)

    def unshare_chain(self, world_id: str, cid: str) -> None:
        def f(rec: TeamRecord) -> None:
            rec.chains.pop(cid, None)
            rec.ticks.pop(cid, None)

        self._edit(world_id, f)

    def set_tick(self, world_id: str, cid: str, step: int, done: bool) -> None:
        if not CHAIN_ID_RE.match(cid) or not 0 < step < 1000:
            raise TeamError("Bad step")

        def f(rec: TeamRecord) -> None:
            if not rec.player.uid:
                raise TeamError("Pick which player you are first")
            rec.ticks.setdefault(cid, {})[str(step)] = (done, _now())

        self._edit(world_id, f)

    # --- background
    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                log.exception("team round failed")
            self._wake.wait(PUSH_DELAY)
            self._wake.clear()

    def tick(self) -> None:
        for world_id in list(self._doc()):
            link = self.link(world_id)
            if link is None:
                continue
            try:
                self._sync(world_id, *link)
            except TeamError as e:
                self._set(world_id, status="error", error=str(e))
            except ShareError as e:
                self._set(world_id, error=str(e))

    def _set(self, world_id: str, **changes) -> None:
        with self._lock:
            doc = self._doc()
            if world_id in doc:
                doc[world_id].update(changes)
                self._save(doc)

    def _sync(self, world_id: str, share: ShareCode, upload_key: str | None) -> None:
        e = self._doc()[world_id]
        base = f"{share.url}/v1/rooms/{share.room}/team"

        # 1. Does the relay know about teams? (checked hourly)
        # An outdated relay is re-checked every minute, so an update shows up quickly.
        every = RELAY_CHECK_EVERY if e.get("relay_version", 0) >= 2 else 60.0
        if e.get("relay_url") != share.url or _now() - e.get("relay_checked", 0) > every:
            status, _, body = _request("GET", f"{share.url}/v1", timeout=20)
            try:
                version = int(json.loads(body).get("version", 1)) if status == 200 else 0
            except (ValueError, AttributeError):
                version = 0
            self._set(world_id, relay_url=share.url, relay_version=version, relay_checked=_now())
            e = self._doc()[world_id]
        if e.get("relay_version", 0) < 2:
            self._set(world_id, status="relay_outdated", error=None)
            return

        # 2. The host registers the team lock once per room.
        if upload_key and e.get("lock_room") != share.room:
            status, _, _ = _request(
                "PUT", f"{base}/lock", data=json.dumps({"hash": lock_hash(team_key(share))}).encode(), key=upload_key, timeout=20
            )
            if status != 200:
                raise TeamError(f"The relay refused the team lock (HTTP {status})")
            self._set(world_id, lock_room=share.room)

        # 3. Push my record when it changed.
        e = self._doc()[world_id]
        if e.get("dirty") or e.get("pushed_room") != share.room:
            rec = TeamRecord.model_validate(e["record"])
            if rec.player.uid or rec.chains or rec.ticks:
                blob = seal(rec.model_dump(mode="json"), share.key, share.room, e["member"])
                status, _, _ = _request("PUT", f"{base}/{e['member']}", data=blob, key=team_key(share), timeout=30)
                if status == 403:
                    self._set(world_id, status="waiting_host", error=None)
                    return
                if status == 401:
                    raise TeamError("The relay rejected the team key. Ask the host for a fresh share code.")
                if status == 409:
                    raise TeamError("This team is full (16 players)")
                if status != 200:
                    raise TeamError(f"The relay refused the update (HTTP {status})")
                with self._lock:
                    doc = self._doc()
                    cur = doc[world_id]
                    if cur.get("record") == e["record"]:
                        cur["dirty"] = False  # unless it changed again meanwhile
                    cur["pushed_room"] = share.room
                    cur["pushed_at"] = _now()
                    self._save(doc)
                self._polled.pop(world_id, None)  # read back soon

        # 4. Pull the others when the team changed (and now and then regardless).
        e = self._doc()[world_id]
        remote = e.get("remote") or {}
        if _now() - self._polled.get(world_id, 0) < POLL_EVERY:
            return
        self._polled[world_id] = _now()
        status, _, body = _request("GET", f"{base}/meta", timeout=20)
        if status != 200:
            raise TeamError(f"The relay answered HTTP {status}")
        version = int(json.loads(body).get("version", 0))
        stale = remote.get("room") != share.room or _now() - remote.get("fetched_at", 0) > REFRESH_EVERY
        if version != remote.get("version") or stale:
            status, _, body = _request("GET", base, timeout=60)
            if status != 200:
                raise TeamError(f"The relay answered HTTP {status}")
            members: dict[str, dict] = {}
            gd = gamedata()
            for m in (json.loads(body).get("members") or [])[:16]:
                mid = str(m.get("id", ""))
                if not MEMBER_RE.match(mid) or mid == e["member"]:
                    continue
                try:
                    blob = base64.b64decode(m.get("data", ""), validate=True)
                    members[mid] = check_record(unseal(blob, share.key, share.room, mid), gd).model_dump(mode="json")
                except (TeamError, ValidationError, ValueError, TypeError) as err:
                    log.info("ignored team record %s: %s", mid, err)
            remote = {"room": share.room, "version": version, "fetched_at": _now(), "members": members}
            self._set(world_id, remote=remote)
        self._set(world_id, status="ready", error=None)
