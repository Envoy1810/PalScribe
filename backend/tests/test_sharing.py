"""Sharing: pack/encrypt/unpack round trip against a fake relay (no network)."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from palscribe import sharing
from palscribe.save.locate import WorldPath, all_worlds, find_worlds, shared_root
from palscribe.sharing import ShareCode, ShareError, Sharing
from palscribe.store import Store


def _fake_world(root: Path, world_id: str = "ABCDEF0123456789ABCDEF0123456789") -> WorldPath:
    w = root / "76561198000000000" / world_id
    (w / "Players").mkdir(parents=True)
    (w / "backup" / "world" / "2026").mkdir(parents=True)
    (w / "Level.sav").write_bytes(b"level" * 100)
    (w / "LevelMeta.sav").write_bytes(b"meta")
    (w / "Players" / "00000000000000000000000000000001.sav").write_bytes(b"player")
    (w / "backup" / "world" / "2026" / "Level.sav").write_bytes(b"old backup")
    os.utime(w / "Level.sav", (1_700_000_000, 1_700_000_000))
    return find_worlds(root)[0]


class FakeRelay:
    def __init__(self):
        self.blobs: dict[str, tuple[int, bytes]] = {}

    def install(self, monkeypatch):
        monkeypatch.setattr(sharing, "check_relay", lambda url, key=None: None)
        monkeypatch.setattr(sharing, "_request", lambda *a, **k: (200, {}, b'{"version": 2}'))  # relay version check
        monkeypatch.setattr(sharing, "upload", self.upload)
        monkeypatch.setattr(sharing, "remote_version", lambda s: self.blobs.get(s.room, (None,))[0])
        monkeypatch.setattr(sharing, "download", lambda s: self.blobs[s.room])
        monkeypatch.setattr(sharing, "delete_remote", lambda s, k: self.blobs.pop(s.room, None))

    def upload(self, share, key, blob):
        assert key == "secret"
        version = int(time.time() * 1000) + len(self.blobs)
        self.blobs[share.room] = (version, blob)
        return version


def test_share_code_roundtrip_and_validation():
    code = ShareCode("https://x.workers.dev", "room_ABC-123_abcdef", os.urandom(32))
    assert ShareCode.decode(code.encode()) == code
    assert ShareCode.decode(code.encode()[:30] + "\n" + code.encode()[30:]) == code  # chat line breaks
    with pytest.raises(ShareError):
        ShareCode.decode("hello")
    with pytest.raises(ShareError):
        ShareCode.decode("palscribe-share:abc")


def test_encryption_is_bound_to_key_and_room():
    key = os.urandom(32)
    blob = sharing.encrypt(b"save data", key, "room1")
    assert b"save data" not in blob
    assert sharing.decrypt(blob, key, "room1") == b"save data"
    with pytest.raises(ShareError):
        sharing.decrypt(blob, os.urandom(32), "room1")
    with pytest.raises(ShareError):
        sharing.decrypt(blob, key, "room2")


def test_host_to_friend_roundtrip(tmp_path, monkeypatch):
    relay = FakeRelay()
    relay.install(monkeypatch)
    world = _fake_world(tmp_path / "host_saves")
    monkeypatch.setenv("PALSCRIBE_SAVE_ROOT", str(tmp_path / "host_saves"))

    host = Sharing(Store(tmp_path / "host_data"))
    host.set_relay("palscribe-relay.example.workers.dev", "secret")
    code = host.share(world.world_id)
    host.tick()
    assert host.status()["worlds"][world.world_id]["error"] is None

    # The friend: own data dir, no local saves.
    monkeypatch.setenv("PALSCRIBE_DATA_DIR", str(tmp_path / "friend_data"))
    monkeypatch.setenv("PALSCRIBE_SAVE_ROOT", str(tmp_path / "friend_saves"))
    changed = []
    friend = Sharing(Store(tmp_path / "friend_data"), on_change=changed.append)
    friend.subscribe(code)
    got = all_worlds()
    assert [w.world_id for w in got] == [world.world_id] and got[0].shared
    copy = got[0].path
    assert (copy / "Level.sav").read_bytes() == b"level" * 100
    assert (copy / "Players" / "00000000000000000000000000000001.sav").is_file()
    assert not (copy / "backup").exists()  # backups are never sent
    assert copy.joinpath("Level.sav").stat().st_mtime == 1_700_000_000  # host's save time kept
    assert changed == [world.world_id]
    sub = friend.status()["subscriptions"][0]
    assert sub["world_id"] == world.world_id and sub["error"] is None

    # A new save on the host reaches the friend.
    monkeypatch.setenv("PALSCRIBE_SAVE_ROOT", str(tmp_path / "host_saves"))
    (world.path / "Level.sav").write_bytes(b"newer")
    monkeypatch.setattr(sharing, "UPLOAD_EVERY", 0)
    host.tick()
    monkeypatch.setenv("PALSCRIBE_SAVE_ROOT", str(tmp_path / "friend_saves"))
    friend.sync(sub["room"])
    assert (all_worlds()[0].path / "Level.sav").read_bytes() == b"newer"

    # Unsubscribing removes the copy.
    friend.unsubscribe(sub["room"])
    assert all_worlds() == [] and not (shared_root() / sub["room"]).exists()


def test_store_hides_sharing_secrets_from_the_ui(tmp_path):
    from fastapi.testclient import TestClient

    from palscribe.api.app import app

    c = TestClient(app)
    assert c.get("/api/store/sharing").status_code == 404
    assert c.put("/api/store/subscriptions", json={}).status_code == 404


def test_deploy_relay_calls(monkeypatch):
    """deploy_relay creates storage, uploads the Worker with both bindings, and enables workers.dev."""
    from palscribe import relay_setup

    calls = []

    def fake_call(self, method, path, body=None, *, raw=None, content_type=None):
        calls.append((method, path.split("?")[0]))
        if path.startswith("/accounts?"):
            return [{"id": "acc"}]
        if path.endswith("/storage/kv/namespaces?per_page=100"):
            return []
        if path.endswith("/storage/kv/namespaces"):
            return {"id": "ns1"}
        if "/workers/scripts/" in path and method == "PUT":
            assert b'"namespace_id": "ns1"' in raw and b'"name": "UPLOAD_KEY"' in raw
            assert b"palscribe-relay" in raw and content_type.startswith("multipart/form-data")
            return {}
        if path.endswith("/workers/subdomain") and method == "GET":
            raise relay_setup._CFError(10007, "no subdomain", path)
        if path.endswith("/workers/subdomain") and method == "PUT":
            return {"subdomain": body["subdomain"]}
        return {}

    monkeypatch.setattr(relay_setup._CF, "call", fake_call)
    r = relay_setup.deploy_relay("tok")
    assert r["url"].startswith("https://palscribe-relay.palscribe-") and r["url"].endswith(".workers.dev")
    assert len(r["upload_key"]) >= 40
    assert ("POST", "/accounts/acc/workers/scripts/palscribe-relay/subdomain") in calls
    with pytest.raises(ShareError):
        relay_setup.deploy_relay("  ")
