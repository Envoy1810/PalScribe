"""Share a world with friends through a relay (a Cloudflare Worker, see relay/).

The host's PalScribe packs the world's save files (no backups), encrypts them with
AES-256-GCM and uploads them to the relay at most once every UPLOAD_EVERY seconds
while the save keeps changing. A friend's PalScribe polls the relay's small meta
record and, when the version moves on, downloads, decrypts and unpacks the world
into `data_dir()/shared/<room>/<world id>/`, where `all_worlds()` lists it.

The share code carries the relay URL, the room id and the decryption key. The
relay never sees the key, so it only ever stores ciphertext. Uploading needs the
relay's upload key, which stays on the host's PC.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import math
import os
import re
import secrets
import shutil
import ssl
import threading
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import truststore
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from palscribe.save.locate import WorldPath, find_worlds, shared_root
from palscribe.store import Store

log = logging.getLogger(__name__)

UPLOAD_EVERY = 120.0  # seconds between uploads of one world (relay free tier: 1,000 writes a day)
POLL_EVERY = 30.0  # seconds between checks for a newer shared save
CODE_PREFIX = "palscribe-share:"
ROOM_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
MAX_BLOB = 25 * 1024 * 1024  # the relay stores at most 24 MB
MAX_FILES = 64  # a world has Level, LevelMeta, LocalData, WorldOption and a few Players/*.sav
FILE_RE = re.compile(r"^(Players/)?[A-Za-z0-9_]{1,64}\.sav$")
MAGIC = b"PSR1"
USER_AGENT = "PalScribe/0.1"
# Verify TLS with the operating system's certificate store. Python's own copy of
# the roots can lag behind: new chains such as Let's Encrypt's YE2 (workers.dev)
# fail with "certificate has expired" even though Windows trusts them.
_TLS = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


class ShareError(Exception):
    """Something the user can act on (bad code, relay unreachable, wrong key)."""


# --- share codes --------------------------------------------------------------


@dataclass(frozen=True)
class ShareCode:
    url: str  # relay base URL, no trailing slash
    room: str  # random id of the mailbox on the relay
    key: bytes  # 32-byte AES key

    def encode(self) -> str:
        raw = json.dumps({"u": self.url, "r": self.room, "k": _b64(self.key)}, separators=(",", ":"))
        return CODE_PREFIX + _b64(raw.encode())

    @classmethod
    def decode(cls, code: str) -> ShareCode:
        code = "".join(code.split())  # tolerate line breaks from chat apps
        if not code.startswith(CODE_PREFIX):
            raise ShareError("That isn't a PalScribe share code. It starts with 'palscribe-share:'.")
        try:
            d = json.loads(_unb64(code[len(CODE_PREFIX) :]))
            share = cls(url=normalize_url(d["u"]), room=str(d["r"]), key=_unb64(d["k"]))
        except Exception:  # noqa: BLE001
            raise ShareError("That share code is incomplete. Copy the whole code and try again.") from None
        if len(share.key) != 32 or not ROOM_RE.match(share.room):
            raise ShareError("That share code is damaged. Ask for it again.")
        check_relay_url(share.url)
        return share


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def normalize_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if "://" not in url:
        url = "https://" + url
    return url


def check_relay_url(url: str) -> None:
    """Relays must be public HTTPS hosts, so a share code can't point PalScribe at
    plain HTTP, this PC or devices on the home network."""
    import ipaddress
    import urllib.parse

    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or u.username or u.password or u.query or u.fragment:
        raise ShareError("The relay address must be a plain https:// address")
    try:
        ipaddress.ip_address(host)
        raise ShareError("The relay address must be a host name, not an IP address")
    except ValueError:
        pass
    if host == "localhost" or host.endswith((".localhost", ".local", ".lan", ".home", ".internal")) or "." not in host:
        raise ShareError("The relay address must be a public host name")


# --- packing and encryption ----------------------------------------------------


def pack(world: WorldPath) -> tuple[bytes, float]:
    """Zip the world's save files (skipping Palworld's backup folder).

    Returns (zip bytes, Level.sav mtime). Raises ShareError if the game rewrote
    the save while it was being read; the caller tries again later.
    """
    before = world.mtime()
    files = [p for p in world.path.rglob("*.sav") if "backup" not in p.relative_to(world.path).parts]
    buf = io.BytesIO()
    manifest = {"format": 1, "world_id": world.world_id, "steam_id": world.steam_id, "mtime": before, "files": {}}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:  # .sav files are already compressed
        for f in sorted(files):
            rel = f.relative_to(world.path).as_posix()
            z.writestr(rel, f.read_bytes())
            manifest["files"][rel] = f.stat().st_mtime
        z.writestr("manifest.json", json.dumps(manifest))
    if world.mtime() != before:
        raise ShareError("The save changed while it was being read")
    return buf.getvalue(), before


def encrypt(data: bytes, key: bytes, room: str) -> bytes:
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(key).encrypt(nonce, data, room.encode())


def decrypt(blob: bytes, key: bytes, room: str) -> bytes:
    if not blob.startswith(MAGIC) or len(blob) < 4 + 12 + 16:
        raise ShareError("The relay sent something that isn't a PalScribe save")
    try:
        return AESGCM(key).decrypt(blob[4:16], blob[16:], room.encode())
    except Exception:  # noqa: BLE001 - InvalidTag
        raise ShareError("Couldn't decrypt the shared save. The share code may be out of date.") from None


def unpack(data: bytes, room: str) -> Path:
    """Unpack a world into shared/<room>/<world id>/, replacing the previous copy.

    The zip came from whoever holds the share code, so it is checked strictly:
    stored (uncompressed) entries only, so it can't expand beyond the blob size,
    a short list of .sav names, and numeric save times.
    """
    if not ROOM_RE.match(room):
        raise ShareError("Invalid share")
    base = shared_root() / room
    tmp = base / f".incoming-{secrets.token_hex(4)}"
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if len(infos) > MAX_FILES + 1 or any(i.compress_type != zipfile.ZIP_STORED for i in infos):
                raise ShareError("The shared save isn't in PalScribe's format")
            if sum(i.file_size for i in infos) > MAX_BLOB:
                raise ShareError("The shared save is too large")
            manifest = json.loads(z.read("manifest.json"))
            world_id = str(manifest.get("world_id", ""))
            files = manifest.get("files")
            if not re.fullmatch(r"[A-Za-z0-9]{1,64}", world_id) or not isinstance(files, dict):
                raise ShareError("The shared save has an invalid manifest")
            base.mkdir(parents=True, exist_ok=True)
            for name, mtime in files.items():
                if not isinstance(name, str) or not FILE_RE.match(name):
                    raise ShareError("The shared save contains an unexpected file")
                if not isinstance(mtime, (int, float)) or not math.isfinite(mtime) or not 0 < mtime < 4e9:
                    raise ShareError("The shared save has invalid save times")
                target = tmp / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(name))
                os.utime(target, (mtime, mtime))  # keep the host's save times ("saved 2 min ago")
        if not (tmp / "Level.sav").is_file():
            raise ShareError("The shared save has no Level.sav")
    except ShareError:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        raise ShareError(f"The shared save is damaged ({type(e).__name__})") from None
    dest = base / world_id
    old = base / f".old-{secrets.token_hex(4)}"
    if dest.exists():
        os.replace(dest, old)
    os.replace(tmp, dest)
    shutil.rmtree(old, ignore_errors=True)
    for other in base.iterdir():  # a share only ever holds one world
        if other.is_dir() and other.name != world_id:
            shutil.rmtree(other, ignore_errors=True)
    return dest


# --- relay client ----------------------------------------------------------------


def _request(method: str, url: str, *, data: bytes | None = None, key: str | None = None, timeout: float = 60):
    headers = {"User-Agent": USER_AGENT}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if data is not None:
        headers["Content-Type"] = "application/octet-stream"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_TLS) as r:
            body = r.read(MAX_BLOB + 1)
            if len(body) > MAX_BLOB:
                raise ShareError("The relay sent more data than a save can be")
            return r.status, dict(r.headers), body
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read(64 * 1024)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        reason = getattr(e, "reason", e)
        raise ShareError(f"Couldn't reach the relay ({reason})") from None


def check_relay(url: str, upload_key: str | None = None) -> None:
    """Raise ShareError unless `url` is a PalScribe relay (and accepts `upload_key`)."""
    check_relay_url(url)
    status, _, body = _request("GET", f"{url}/v1")
    try:
        ok = status == 200 and json.loads(body).get("service") == "palscribe-relay"
    except ValueError:
        ok = False
    if not ok:
        raise ShareError("That address isn't a PalScribe relay")
    if upload_key is not None:
        status, _, _ = _request("GET", f"{url}/v1/auth", key=upload_key)
        if status != 200:
            raise ShareError("The relay rejected that upload key")


def upload(share: ShareCode, upload_key: str, blob: bytes) -> int:
    status, _, body = _request("PUT", f"{share.url}/v1/rooms/{share.room}", data=blob, key=upload_key, timeout=180)
    if status == 401:
        raise ShareError("The relay rejected the upload key")
    if status == 413:
        raise ShareError("The save is too large for the relay")
    if status != 200:
        raise ShareError(f"The relay refused the upload (HTTP {status})")
    return int(json.loads(body)["version"])


def remote_version(share: ShareCode) -> int | None:
    status, _, body = _request("GET", f"{share.url}/v1/rooms/{share.room}/meta", timeout=20)
    if status == 404:
        return None
    if status != 200:
        raise ShareError(f"The relay answered HTTP {status}")
    return int(json.loads(body)["version"])


def download(share: ShareCode) -> tuple[int, bytes]:
    status, headers, body = _request("GET", f"{share.url}/v1/rooms/{share.room}", timeout=180)
    if status == 404:
        raise ShareError("Nothing has been shared with this code yet, or the host stopped sharing")
    if status != 200:
        raise ShareError(f"The relay answered HTTP {status}")
    version = int({k.lower(): v for k, v in headers.items()}.get("x-version", 0))
    return version, body


def delete_remote(share: ShareCode, upload_key: str) -> None:
    _request("DELETE", f"{share.url}/v1/rooms/{share.room}", key=upload_key)


# --- the background service --------------------------------------------------------


def _now() -> float:
    return time.time()


class Sharing:
    """Keeps shared worlds uploaded and subscribed worlds downloaded.

    State lives in two store documents that never leave this PC:
      sharing:       {"relay": {"url", "upload_key"}, "worlds": {world_id: {"room", "key", ...status}}}
      subscriptions: {room: {"url", "key", "world_id", "name", "version", ...status}}
    """

    def __init__(self, store: Store | None = None, on_change=None):
        self.store = store or Store()
        self.on_change = on_change  # called with a world id after a new copy is unpacked
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._last_poll: dict[str, float] = {}

    # state helpers
    def _sharing(self) -> dict[str, Any]:
        d = self.store.get("sharing") or {}
        d.setdefault("relay", None)
        d.setdefault("worlds", {})
        return d

    def _subs(self) -> dict[str, Any]:
        return self.store.get("subscriptions") or {}

    # --- host side
    def set_relay(self, url: str | None, upload_key: str | None) -> None:
        with self._lock:
            d = self._sharing()
            if not url:
                d["relay"] = None
            else:
                url = normalize_url(url)
                check_relay(url, upload_key or "")
                d["relay"] = {"url": url, "upload_key": upload_key, "ready": True}
            self.store.put("sharing", d)

    def setup_relay(self, token: str) -> None:
        """Deploy a relay to the host's Cloudflare account with an API token and use it.

        A brand-new workers.dev address can take a few minutes to get its certificate,
        so the relay is saved as not ready; tick() checks it and starts uploading once
        it answers.
        """
        from palscribe.relay_setup import deploy_relay

        relay = deploy_relay(token)
        with self._lock:
            d = self._sharing()
            d["relay"] = {"url": relay["url"], "upload_key": relay["upload_key"], "ready": False}
            # Existing shares keep their codes when the address is unchanged.
            self.store.put("sharing", d)
        self._relay_checked = 0.0
        self._wake.set()

    def _check_pending_relay(self) -> bool:
        """True when the relay is usable. A pending one is re-checked every 20 s."""
        d = self._sharing()
        relay = d["relay"]
        if not relay:
            return False
        if relay.get("ready", True):
            return True
        if _now() - getattr(self, "_relay_checked", 0.0) < 20:
            return False
        self._relay_checked = _now()
        try:
            check_relay(relay["url"], relay["upload_key"])
        except ShareError:
            return False
        with self._lock:
            d = self._sharing()
            if d["relay"] and d["relay"]["url"] == relay["url"]:
                d["relay"]["ready"] = True
                self.store.put("sharing", d)
        return True

    def share(self, world_id: str) -> str:
        with self._lock:
            d = self._sharing()
            relay = d["relay"]
            if not relay:
                raise ShareError("Set up a relay first")
            entry = d["worlds"].get(world_id)
            if not entry or entry.get("url") != relay["url"]:
                entry = {"url": relay["url"], "room": secrets.token_urlsafe(18), "key": _b64(os.urandom(32))}
                d["worlds"][world_id] = entry
                self.store.put("sharing", d)
        self._wake.set()
        return self.code_for(entry)

    @staticmethod
    def code_for(entry: dict) -> str:
        return ShareCode(entry["url"], entry["room"], _unb64(entry["key"])).encode()

    def unshare(self, world_id: str) -> None:
        with self._lock:
            d = self._sharing()
            entry = d["worlds"].pop(world_id, None)
            self.store.put("sharing", d)
        if entry and d["relay"]:
            try:
                delete_remote(ShareCode(entry["url"], entry["room"], b""), d["relay"]["upload_key"])
            except ShareError:
                log.info("couldn't delete %s from the relay", world_id)

    def _upload_due(self, local: dict[str, WorldPath]) -> None:
        d = self._sharing()
        relay = d["relay"]
        if not relay:
            return
        for world_id, entry in list(d["worlds"].items()):
            w = local.get(world_id)
            if w is None:
                continue
            mtime = w.mtime()
            if entry.get("uploaded_mtime") == mtime:
                continue
            if _now() - entry.get("uploaded_at", 0) < UPLOAD_EVERY and entry.get("uploaded_mtime"):
                continue
            if entry.get("error") and _now() - entry.get("error_at", 0) < 30:
                continue  # back off after a failed upload
            share = ShareCode(entry["url"], entry["room"], _unb64(entry["key"]))
            try:
                data, mtime = pack(w)
                version = upload(share, relay["upload_key"], encrypt(data, share.key, share.room))
                status = {"uploaded_mtime": mtime, "uploaded_at": _now(), "version": version, "size": len(data), "error": None}
            except ShareError as e:
                status = {"error": str(e), "error_at": _now()}
                if "changed while" in str(e):
                    continue  # just try again next round
            except Exception as e:  # noqa: BLE001
                log.exception("upload of %s failed", world_id)
                status = {"error": f"Upload failed: {e}", "error_at": _now()}
            with self._lock:
                cur = self._sharing()
                if world_id in cur["worlds"]:
                    cur["worlds"][world_id].update(status)
                    self.store.put("sharing", cur)

    # --- friend side
    def subscribe(self, code: str) -> dict:
        share = ShareCode.decode(code)
        check_relay(share.url)
        with self._lock:
            subs = self._subs()
            subs[share.room] = {"url": share.url, "key": _b64(share.key), "added_at": _now()}
            self.store.put("subscriptions", subs)
        self._last_poll.pop(share.room, None)
        self.sync(share.room)  # first download now, so the world shows up right away
        return self._subs().get(share.room, {})

    def unsubscribe(self, room: str) -> None:
        if not ROOM_RE.match(room):  # never build a path from anything else (e.g. "..")
            return
        with self._lock:
            subs = self._subs()
            if subs.pop(room, None) is None:
                return
            self.store.put("subscriptions", subs)
        target = (shared_root() / room).resolve()
        if target.parent == shared_root().resolve():
            shutil.rmtree(target, ignore_errors=True)

    def sync(self, room: str) -> None:
        """Download the subscription's world if the relay has a newer version."""
        subs = self._subs()
        sub = subs.get(room)
        if not sub:
            return
        self._last_poll[room] = _now()
        share = ShareCode(sub["url"], room, _unb64(sub["key"]))
        status: dict[str, Any]
        world_id = None
        try:
            latest = remote_version(share)
            if latest is None:
                status = {"error": "Nothing shared yet. The host's PalScribe uploads within a minute or two of sharing."}
            elif latest == sub.get("version") and (shared_root() / room).is_dir():
                status = {"checked_at": _now(), "error": None}
            else:
                version, blob = download(share)
                if version < latest:  # relay still has the previous blob; try again next poll
                    return
                dest = unpack(decrypt(blob, share.key, room), room)
                world_id = dest.name
                status = {"version": version, "synced_at": _now(), "checked_at": _now(), "world_id": world_id, "error": None}
        except ShareError as e:
            status = {"error": str(e), "checked_at": _now()}
        except Exception as e:  # noqa: BLE001
            log.exception("sync of %s failed", room)
            status = {"error": f"Sync failed: {e}", "checked_at": _now()}
        with self._lock:
            cur = self._subs()
            if room in cur:
                cur[room].update(status)
                self.store.put("subscriptions", cur)
        if world_id and self.on_change:
            self.on_change(world_id)

    # --- status for the UI
    def status(self) -> dict:
        d = self._sharing()
        relay = d["relay"]
        shared_world_names = {}
        for w in find_worlds(shared_root()):
            shared_world_names[w.steam_id] = w.world_id
        return {
            "relay": {"url": relay["url"], "ready": relay.get("ready", True), "version": relay.get("version")} if relay else None,
            "worlds": {
                wid: {
                    "code": self.code_for(e),
                    "uploaded_at": e.get("uploaded_at"),
                    "size": e.get("size"),
                    "error": e.get("error"),
                }
                for wid, e in d["worlds"].items()
            },
            "subscriptions": [
                {
                    "room": room,
                    "relay": s["url"],
                    "world_id": s.get("world_id") or shared_world_names.get(room),
                    "synced_at": s.get("synced_at"),
                    "checked_at": s.get("checked_at"),
                    "error": s.get("error"),
                }
                for room, s in self._subs().items()
            ],
        }

    # --- loop
    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                log.exception("sharing round failed")
            self._wake.wait(5.0)
            self._wake.clear()

    def _check_relay_version(self) -> None:
        """Note the relay's version (hourly), so the UI can say when it needs an update."""
        relay = self._sharing()["relay"]
        if not relay or not relay.get("ready", True) or _now() - relay.get("version_checked", 0) < 3600:
            return
        try:
            status, _, body = _request("GET", f"{relay['url']}/v1", timeout=20)
            version = int(json.loads(body).get("version", 1)) if status == 200 else None
        except (ShareError, ValueError, AttributeError):
            version = None
        with self._lock:
            d = self._sharing()
            if d["relay"] and d["relay"]["url"] == relay["url"]:
                d["relay"]["version_checked"] = _now()
                if version is not None:
                    d["relay"]["version"] = version
                self.store.put("sharing", d)

    def tick(self) -> None:
        self._check_relay_version()
        if self._sharing()["worlds"] and self._check_pending_relay():
            self._upload_due({w.world_id: w for w in find_worlds()})
        for room in list(self._subs()):
            if _now() - self._last_poll.get(room, 0) >= POLL_EVERY:
                self.sync(room)
