"""Team chains: host and friend sync through a fake relay that follows worker.js."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time

import pytest

from palscribe import team as team_mod
from palscribe.breeding.plan import to_plan
from palscribe.breeding.solver import solve
from palscribe.gamedata import gamedata
from palscribe.model.models import Location, Pal
from palscribe.sharing import Sharing, _b64
from palscribe.store import Store
from palscribe.team import Team, TeamChain, TeamError

WORLD = "ABCDEF0123456789ABCDEF0123456789"
ROOM = "room_ABCDEFGHIJKLMNOP"
URL = "https://palscribe-relay.example.workers.dev"
KEY = os.urandom(32)


class FakeRelay:
    """The team routes of relay/worker.js, in memory."""

    def __init__(self, version: int = 2):
        self.version = version
        self.kv: dict[str, object] = {}
        self.writes = 0

    def __call__(self, method, url, *, data=None, key=None, timeout=60):
        path = url[len(URL):]
        if path == "/v1":
            return 200, {}, json.dumps({"service": "palscribe-relay", "version": self.version}).encode()
        if self.version < 2:
            return 404, {}, b'{"error":"not found"}'
        assert path.startswith(f"/v1/rooms/{ROOM}/team")
        part = path[len(f"/v1/rooms/{ROOM}/team"):].lstrip("/")
        if method == "GET" and part == "meta":
            return 200, {}, json.dumps({"version": self.kv.get("ver", 0)}).encode()
        if method == "GET" and not part:
            members = [
                {"id": m, "version": 1, "data": base64.b64encode(self.kv[f"rec:{m}"]).decode()} for m in self.kv.get("idx", [])
            ]
            return 200, {}, json.dumps({"version": self.kv.get("ver", 0), "members": members}).encode()
        if method == "PUT" and part == "lock":
            if key != "upload-secret":
                return 401, {}, b"{}"
            self.kv["lock"] = json.loads(data)["hash"]
            return 200, {}, b"{}"
        if method == "PUT":
            if "lock" not in self.kv:
                return 403, {}, b"{}"
            if hashlib.sha256((key or "").encode()).hexdigest() != self.kv["lock"]:
                return 401, {}, b"{}"
            self.kv.setdefault("idx", [])
            if part not in self.kv["idx"]:
                self.kv["idx"].append(part)
            self.kv[f"rec:{part}"] = data
            self.kv["ver"] = time.time_ns()
            self.writes += 1
            return 200, {}, b"{}"
        return 405, {}, b"{}"


def _host(tmp_path) -> Team:
    store = Store(tmp_path / "host")
    store.put("sharing", {"relay": {"url": URL, "upload_key": "upload-secret", "ready": True},
                          "worlds": {WORLD: {"url": URL, "room": ROOM, "key": _b64(KEY)}}})
    return Team(Sharing(store), store)


def _friend(tmp_path, name="friend") -> Team:
    store = Store(tmp_path / name)
    store.put("subscriptions", {ROOM: {"url": URL, "key": _b64(KEY), "world_id": WORLD}})
    return Team(Sharing(store), store)


@pytest.fixture
def relay(monkeypatch):
    r = FakeRelay()
    monkeypatch.setattr(team_mod, "_request", r)
    return r


@pytest.fixture(scope="module")
def chain() -> TeamChain:
    gd = gamedata()
    pals = [
        Pal(instance_id="a", character_id="MonochromeQueen", species="MonochromeQueen", gender="male",
            passives=["CraftSpeed_up2"], location=Location(kind="palbox"), owner_uid="uid-1", owner_name="Envoy"),
        Pal(instance_id="b", character_id="MonochromeQueen", species="MonochromeQueen", gender="female",
            passives=["Rare"], location=Location(kind="palbox"), owner_name="Tataii"),
    ]
    plan = to_plan(solve(pals, "MonochromeQueen", ["CraftSpeed_up2", "Rare"], gd), "MonochromeQueen", ["CraftSpeed_up2", "Rare"], gd)
    return TeamChain(plan=plan, query="target=MonochromeQueen", saved_at="2026-12-24T10:00:00Z", baseline={"1": ["x"]})


def _sync(*teams: Team) -> None:
    for t in teams:
        t._polled.clear()
        t.tick()


def test_off_without_sharing(tmp_path, relay):
    assert Team(Sharing(Store(tmp_path)), Store(tmp_path)).state(WORLD) == {"status": "off"}


def test_host_and_friend_share_chains_and_ticks(tmp_path, relay, chain):
    host, friend = _host(tmp_path), _friend(tmp_path)
    assert host.state(WORLD)["host"] is True and friend.state(WORLD)["host"] is False

    with pytest.raises(TeamError, match="which player"):
        host.share_chain(WORLD, "chainAAAA", chain.model_copy())
    host.set_player(WORLD, "uid-1", "Envoy")
    friend.set_player(WORLD, "uid-2", "Tataii")
    host.share_chain(WORLD, "chainAAAA", chain.model_copy())
    _sync(host, friend, host)

    s = friend.state(WORLD)
    assert s["status"] == "ready"
    assert [(c["id"], c["owner"], c["mine"]) for c in s["chains"]] == [("chainAAAA", "Envoy", False)]
    assert s["chains"][0]["baseline"] == {"1": ["x"]}
    assert {m["name"] for m in s["members"]} == {"Envoy", "Tataii"}
    assert "uid-1" not in json.dumps(s["chains"])  # pal owner ids are slimmed away

    # The friend ticks step 1; the host sees who did it. Then the host unticks it: newest wins.
    friend.set_tick(WORLD, "chainAAAA", 1, True)
    _sync(friend, host)
    t = host.state(WORLD)["chains"][0]["ticks"]["1"]
    assert t["done"] is True and t["by"] == "Tataii"
    time.sleep(0.01)
    host.set_tick(WORLD, "chainAAAA", 1, False)
    _sync(host, friend)
    assert friend.state(WORLD)["chains"][0]["ticks"]["1"]["done"] is False

    # Unsharing removes it for everyone.
    host.unshare_chain(WORLD, "chainAAAA")
    _sync(host, friend)
    assert friend.state(WORLD)["chains"] == []


def test_records_are_encrypted_and_bound_to_their_slot(tmp_path, relay, chain):
    host = _host(tmp_path)
    host.set_player(WORLD, "uid-1", "Envoy")
    host.share_chain(WORLD, "chainAAAA", chain.model_copy())
    _sync(host)
    member = relay.kv["idx"][0]
    blob = relay.kv[f"rec:{member}"]
    assert b"Envoy" not in blob and b"MonochromeQueen" not in blob
    team_mod.unseal(blob, KEY, ROOM, member)
    with pytest.raises(TeamError):
        team_mod.unseal(blob, KEY, ROOM, "someoneElse1")  # moved to another slot
    with pytest.raises(TeamError):
        team_mod.unseal(blob, os.urandom(32), ROOM, member)


def test_friend_waits_for_host_and_needs_new_relay(tmp_path, monkeypatch, chain):
    relay = FakeRelay()
    monkeypatch.setattr(team_mod, "_request", relay)
    friend = _friend(tmp_path)
    friend.state(WORLD)
    friend.set_player(WORLD, "uid-2", "Tataii")
    _sync(friend)
    assert friend.state(WORLD)["status"] == "waiting_host"  # no lock until the host's app registers it

    old = FakeRelay(version=1)
    monkeypatch.setattr(team_mod, "_request", old)
    f2 = _friend(tmp_path, "friend2")
    f2.state(WORLD)
    _sync(f2)
    assert f2.state(WORLD)["status"] == "relay_outdated"


def test_hostile_records_are_ignored(tmp_path, relay, chain):
    host, friend = _host(tmp_path), _friend(tmp_path)
    host.set_player(WORLD, "uid-1", "Envoy")
    host.share_chain(WORLD, "chainAAAA", chain.model_copy())
    _sync(host)
    lock_key = team_mod.team_key(team_mod.ShareCode(URL, ROOM, KEY))

    def put(member, record):
        blob = team_mod.seal(record, KEY, ROOM, member) if isinstance(record, dict) else record
        assert relay(method="PUT", url=f"{URL}/v1/rooms/{ROOM}/team/{member}", data=blob, key=lock_key)[0] == 200

    bad_plan = json.loads(chain.model_dump_json())
    bad_plan["plan"]["tree"]["species"] = "<img onerror=x>"
    put("evilAAAAAAAA", {"player": {"uid": "u", "name": "Mallory"}, "chains": {"chainBBBB": bad_plan}})
    put("evilBBBBBBBB", b"garbage that isn't a record")
    put("evilCCCCCCCC", {"player": {"uid": "u"}, "chains": {"../../x": json.loads(chain.model_dump_json())}})
    friend.state(WORLD)  # opening the Chains page starts the sync
    _sync(friend)
    s = friend.state(WORLD)
    assert [c["id"] for c in s["chains"]] == ["chainAAAA"]  # only the good one
    assert "<img" not in json.dumps(s)


def test_team_key_is_not_the_share_key():
    share = team_mod.ShareCode(URL, ROOM, KEY)
    k = team_mod.team_key(share)
    assert base64.urlsafe_b64decode(k + "=") != KEY
    assert k != team_mod.team_key(team_mod.ShareCode(URL, ROOM + "x", KEY))  # differs per room


def test_team_endpoints(tmp_path, relay, monkeypatch, chain):
    from fastapi.testclient import TestClient

    from palscribe.api import app as app_mod

    monkeypatch.setattr(app_mod, "_team", _host(tmp_path))
    c = TestClient(app_mod.app)
    assert c.get(f"/api/worlds/{WORLD}/team").json()["status"] in ("connecting", "ready")
    assert c.post(f"/api/worlds/{WORLD}/team/chains", json={"id": "chainAAAA", **json.loads(chain.model_dump_json())}).status_code == 400
    assert c.put(f"/api/worlds/{WORLD}/team/me", json={"uid": "uid-1", "name": "Envoy"}).json()["me"]["name"] == "Envoy"
    r = c.post(f"/api/worlds/{WORLD}/team/chains", json={"id": "chainAAAA", **json.loads(chain.model_dump_json())})
    assert r.status_code == 200 and r.json()["chains"][0]["mine"]
    assert c.put(f"/api/worlds/{WORLD}/team/chains/chainAAAA/ticks", json={"step": 1, "done": True}).status_code == 200
    assert c.put(f"/api/worlds/{WORLD}/team/chains/chainAAAA/ticks", json={"step": 1, "done": True},
                 headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.get("/api/store/team").status_code == 404  # never served raw
