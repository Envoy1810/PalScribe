"""Phase 0 spike: decode .sav files to JSON for inspection.

Usage: uv run python scripts/dump_save.py <file.sav> <out.json>
"""

import json
import logging
import sys
import time

from palworld_save_tools.json_tools import CustomEncoder

from palscribe.save.gvas import parse_gvas
from palscribe.save.sav import read_sav


def main(src: str, dst: str) -> None:
    logging.basicConfig(level=logging.INFO)
    t = time.time()
    raw = read_sav(src)
    print(f"decompressed {len(raw):,} bytes in {time.time() - t:.1f}s")
    t = time.time()
    data = parse_gvas(raw)
    print(f"parsed GVAS in {time.time() - t:.1f}s")
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(data, f, cls=CustomEncoder, indent=1, allow_nan=True)
    print(f"wrote {dst}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
