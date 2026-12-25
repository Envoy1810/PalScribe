# PalScribe

Local app that reads Palworld saves (read-only) to track pals and players, and plans breeding chains. Plan: `docs/` and the phases below.

## Layout
- `backend/` is Python 3.12, managed with uv. Run `uv run palscribe` to serve the API at http://127.0.0.1:8000.
  - `palscribe/save/`: decoding saves.
    - `sav.py` handles PlM (Oodle) and PlZ decompression.
    - `gvas.py` patches palworld-save-tools 0.24 for Palworld 1.0: it adds SetProperty and makes the decoders fail-soft. A Map, Array or Struct property that doesn't parse is skipped by its stored size and logged once (e.g. `RaidBossAreaInstanceSaveDataMap…BaseCampWorkerSpawnedByPlayerMap`, keyed by PalInstanceID structs).
    - `loader.py` copies the files to a temp folder, parses them, and caches by mtime.
    - `locate.py` finds worlds. The root is `PALSCRIBE_SAVE_ROOT`, else the folder chosen in the app (`settings` store document), else the Steam folder. `find_worlds` accepts the SaveGames, account or world folder.
    - `pick.py` shows a native folder dialog: the pywebview one in the desktop app, else PowerShell's.
  - `palscribe/model/`: `models.py` holds the pydantic API models; `extract.py` turns raw GVAS dicts into models. `items.py` decodes item slots and keeps only owned containers (player inventory and key items, base buildings, guild chests; never the world's treasure chests) as `World.items`.
  - `palscribe/gamedata/`: species, passives, moves and the breeding table, vendored from Pal Calc (MIT) into `data/`. Regenerate with `scripts/build_gamedata.py`. Lookups ignore case.
  - `palscribe/gamedata/encyclopedia.py`: joins `data/wiki_pals.json` (Palworld Wiki Cargo tables, CC BY-SA 4.0) with the species list, matching by code and then by name, since the wiki has typos like `WingGolen`. It also lists the parent pairs for each pal. Regenerate the data with `scripts/build_wikidata.py`. The wiki can't be iframed (X-Frame-Options), so `/api/wiki/page` fetches the parsed HTML and `_clean_wiki_html` strips scripts and handlers before the Wiki tab renders it.
  - `palscribe/breeding/`: `rules.py` has the passive odds, `solver.py` the cheapest-first chain search (with optional gender reversers and a Pal Surgery Table finish), `plan.py` the API models, `supplies.py` the gold, reversers and implants the chosen players own. Surgery costs and implant ids are in `passives.json` (`surgery_cost`, `surgery_item`). See `docs/BREEDING.md`.
  - `palscribe/history.py`: one SQLite snapshot per save version, stored in `PALSCRIBE_DATA_DIR` (default `~/.palscribe/history`), never in the repo. Tests point it at a temp dir (`tests/conftest.py`).
  - `palscribe/desktop.py`: entry point of the portable `PalScribe.exe`. It runs the server on a free 127.0.0.1 port and opens a pywebview (WebView2) window, or the browser as a fallback. `app.py` serves the built UI (`frontend/dist`, or `ui/` inside the exe) when it exists. Licensed GPL-3.0 (the exe bundles GPL pyooz). After changing dependencies, regenerate `THIRD-PARTY-NOTICES.txt` with `scripts/build_notices.py`; the exe bundles it and `LICENSE`. Build with `backend/packaging/build.ps1`, which runs PyInstaller with `palscribe.spec` (one file, windowed, no UPX).
  - `palscribe/sharing.py`: shares a world with friends through the relay in `relay/` (a Cloudflare Worker with KV; see `relay/README.md`). The host packs the save files (not `backup/`), encrypts them with AES-GCM, and uploads at most every 2 min. Friends poll every 30 s and unpack into `PALSCRIBE_DATA_DIR/shared/<room>/<world id>`. `locate.all_worlds()` lists those next to local worlds, with `shared=True`. The relay URL, upload key and share keys live in the `sharing`/`subscriptions` store documents (`store.INTERNAL`), never served through `/api/store`. `relay_setup.py` deploys that Worker (`palscribe/relay/worker.js`, bundled in the exe) to the host's own account from a pasted API token (never stored): KV namespace, script upload with bindings, workers.dev subdomain. A new relay is saved with `ready: False` until it answers. HTTPS goes through `truststore` (the Windows certificate store), because Python's own roots reject workers.dev's Let's Encrypt YE2 chain.
  - `palscribe/chain_io.py`: chain export/import. A `.json` file (`format: palscribe-chains`) or the same JSON deflated behind `PSCHAIN1:`. Pals are slimmed to what a step card shows. Imports are untrusted: size, nesting and zip-bomb caps, then strict models and known species/passive codes (`check_plan`, also used for team chains). The save dialog is `pick.pick_save_file`.
  - `palscribe/team.py`: team chains in a shared world. Each player's PalScribe derives a team key from the share key (HKDF); the host registers its SHA-256 with the relay (team lock), so anyone with the share code can write but the relay can't read. Each player writes only their own encrypted record (player, shared chains, hand ticks; AAD binds it to its slot) and merges everyone's; newest tick wins. Polls the team version every 30 s, re-reads everything every 5 min. Needs relay version 2 (`relay/worker.js` team routes); older relays show "needs an update". State is the `team` store document (internal). Worker tests: `node --test relay/test/worker.test.mjs`.
  - `palscribe/store.py`: JSON documents the UI saves (active breeding chains, passive sets) in `PALSCRIBE_DATA_DIR/store`. Only names in `DOCUMENTS` are allowed. Never use browser localStorage for user data.
  - `palscribe/api/app.py`: FastAPI. All routes live under `/api`. The `local_only` middleware refuses a foreign Host header (DNS rebinding) and cross-site writes (Origin / Sec-Fetch-Site), and adds a strict CSP; tests set `PALSCRIBE_TESTING=1` so TestClient's `testserver` host passes. Anything from a share code or relay is untrusted: `check_relay_url` (public https only), `unpack` (stored zips, `.sav` names, size caps), `sav.MAX_UNCOMPRESSED`. Security regressions live in `tests/test_security.py`. A watcher thread polls the save folders every 3 s. It re-parses changed worlds that were opened, records history, and pushes `world_saved` on `/api/events` (SSE).
- `docs/SAVE-FORMAT.md`: field reference, verified against a real save. Update it whenever you learn something new about the format.

## Rules
- Never write to save files. Never commit `.sav` files or decoded dumps; they hold personal data.
- Save fields are omitted when they hold their default value. Always read them with defaults through `extract.v(prop, default)`.
- Species, passive and move ids are internal codes (e.g. `GoldenHorse`, `CraftSpeed_up2`). Display names come from `/api/gamedata`. On the frontend, all labels go through `display.ts`.

## Commands
- Tests: `cd backend; uv run pytest -q`. `tests/test_real_save.py` uses the real saves on this machine and is skipped if there are none.
- Summary of the newest world: `cd backend; uv run python scripts/world_summary.py`.

## Phases
0 save discovery ✅ · 1 backend loader/models/API ✅ · 2 React frontend ✅ (`frontend/`, `npm run dev` on :5173, proxies /api to :8000) · 3 gamedata + breeding solver + planner ✅ · 4 eggs, Paldeck, live reload, history, plan tracking ✅
