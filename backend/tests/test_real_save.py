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
