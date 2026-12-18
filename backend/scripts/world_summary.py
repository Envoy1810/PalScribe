"""Print a summary of the newest (or given) world through the domain model."""

import collections
import sys
import time

from palscribe.model.extract import build_world
from palscribe.save.loader import load_world
from palscribe.save.locate import find_worlds


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    worlds = find_worlds()
    world = next((w for w in worlds if len(sys.argv) < 2 or w.world_id == sys.argv[1]), None)
    if world is None:
        sys.exit("world not found")
    t = time.time()
    w = build_world(load_world(world))
    print(f"{w.name} (host {w.host_name}, day {w.in_game_day}) loaded in {time.time() - t:.1f}s")
    print("bases:", w.base_ids)
    for p in w.players:
        print(f"- {p.name} Lv{p.level}: {p.pal_count} pals; stats {p.status_points.model_dump(exclude={'other'})}")
        print(f"  progress {p.progress.model_dump()}; paldeck {p.paldeck.unlocked} unlocked")
    print("pals by source/location:", dict(collections.Counter((p.source, p.location.kind) for p in w.pals)))
    for p in w.pals:
        if p.location.kind == "party":
            print(f"  party[{p.owner_name}] {p.character_id} Lv{p.level} {p.passives}")


if __name__ == "__main__":
    main()
