"""Integration tests against the real saves on this machine (skipped if none)."""

import pytest
from fastapi.testclient import TestClient

from palscribe.api.app import app
from palscribe.save.locate import find_worlds

WORLDS = find_worlds()
pytestmark = pytest.mark.skipif(not WORLDS, reason="no Palworld saves found")


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


@pytest.fixture(scope="module")
def world_id():
    return WORLDS[0].world_id


def test_lists_worlds(client):
    worlds = client.get("/api/worlds").json()
    assert worlds and all("id" in w for w in worlds)


def test_world_and_players(client, world_id):
    world = client.get(f"/api/worlds/{world_id}").json()
    assert "pals" not in world
    assert world["players"], "expected at least one player"
    for p in world["players"]:
        assert p["name"] and p["level"] >= 1


def test_pals_are_located_and_valid(client, world_id):
    pals = client.get(f"/api/worlds/{world_id}/pals").json()
    assert len(pals) > 0
    kinds = {p["location"]["kind"] for p in pals}
    assert "party" in kinds or "palbox" in kinds
    for p in pals:
        assert p["species"] and p["character_id"] != "None"
        assert 1 <= p["level"] <= 80
        assert all(0 <= x <= 100 for x in p["ivs"].values())
        assert len(p["passives"]) <= 4
        assert 0 <= p["condenser_stars"] <= 4


def test_party_sizes(client, world_id):
    pals = client.get(f"/api/worlds/{world_id}/pals", params={"location": "party"}).json()
    per_owner = {}
    for p in pals:
        per_owner[p["owner_uid"]] = per_owner.get(p["owner_uid"], 0) + 1
    assert all(n <= 5 for n in per_owner.values())


def test_passive_filter(client, world_id):
    pals = client.get(f"/api/worlds/{world_id}/pals").json()
    with_passive = next(p for p in pals if p["passives"])
    passive = with_passive["passives"][0]
    filtered = client.get(f"/api/worlds/{world_id}/pals", params={"passive": passive}).json()
    assert filtered and all(passive in p["passives"] for p in filtered)


def test_pal_detail_roundtrip(client, world_id):
    pal = client.get(f"/api/worlds/{world_id}/pals", params={"limit": 1}).json()[0]
    detail = client.get(f"/api/worlds/{world_id}/pals/{pal['instance_id']}").json()
    assert detail == pal


def test_breeding_uses_only_chosen_players(client, world_id):
    """`owners` limits owned pals to those players (base workers aside); `owner` still works."""
    world = client.get(f"/api/worlds/{world_id}").json()
    pals = client.get(f"/api/worlds/{world_id}/pals").json()
    # An owned pal with at most 3 passives is itself a valid result when 3 extra passives are allowed.
    species = next(
        p["species"]
        for p in pals
        if p["location"]["kind"] != "base" and p["owner_uid"] and not p["species"].upper().startswith("BOSS_") and len(p["passives"]) <= 3
    )
    uid = next(p["owner_uid"] for p in pals if p["species"] == species and p["location"]["kind"] != "base")
    others = [p["uid"] for p in world["players"] if p["uid"] != uid]
    req = {"target": species, "passives": [], "include_base": False, "include_eggs": False, "max_final_junk": 3}

    def owned(plan):
        return [n for n in [plan["tree"]] if n and n["kind"] == "owned"]

    mine = client.post(f"/api/worlds/{world_id}/breeding/solve", json={**req, "owners": [uid]}).json()
    assert mine["found"], mine["reason"]
    assert owned(mine) and owned(mine)[0]["pal"]["owner_uid"] == uid
    legacy = client.post(f"/api/worlds/{world_id}/breeding/solve", json={**req, "owner": uid}).json()
    assert legacy["found"] and owned(legacy)
    if others and not any(p["species"] == species and p["owner_uid"] in others for p in pals):
        theirs = client.post(f"/api/worlds/{world_id}/breeding/solve", json={**req, "owners": others}).json()
        assert not owned(theirs)
