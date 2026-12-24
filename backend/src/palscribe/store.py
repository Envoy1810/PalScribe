"""Small JSON documents the app saves: active breeding chains, passive sets and settings.

Stored as files under `PALSCRIBE_DATA_DIR/store/` (default `~/.palscribe/store/`),
next to the history snapshots, so they stay on this computer and survive browser
data being cleared.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from palscribe.history import data_dir

# Documents the UI may read and write through /api/store. Anything else is rejected.
DOCUMENTS = {"chains", "passive_sets", "settings"}
# Documents only the backend uses. They hold secrets (relay upload key, share keys),
# so they are never served through /api/store.
INTERNAL = {"sharing", "subscriptions", "team"}


class Store:
    def __init__(self, root: Path | None = None):
        self.root = (root or data_dir()) / "store"
        self._lock = threading.Lock()

    def _path(self, name: str) -> Path:
        if name not in DOCUMENTS and name not in INTERNAL:
            raise KeyError(name)
        return self.root / f"{name}.json"

    def get(self, name: str) -> Any:
        path = self._path(name)
        with self._lock:
            if not path.is_file():
                return None
            return json.loads(path.read_text(encoding="utf-8"))

    def put(self, name: str, value: Any) -> None:
        path = self._path(name)
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, path)  # atomic, so a crash never leaves a half-written file
