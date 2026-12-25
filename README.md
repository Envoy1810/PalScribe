# PalScribe

A local web app for Palworld that reads your save files and shows everything in them: players, every pal with its IVs, passives and moves, bred eggs before they hatch, Paldeck progress, and how your world changes over time. Its main feature is a **breeding planner**. Pick a pal and up to four passives, and it finds the breeding chain with the fewest expected eggs using the pals you already own.

PalScribe only **reads** saves. It works on a copy of the files and never writes back.

## Features

- **Pals:** search and filter all pals across party, palbox, base workers and dimensional storage, by species, passive (by name or effect, e.g. "work speed"), owner, location, gender, alpha or lucky.
- **Breeding planner:**
  - Gives step-by-step chains with the odds per egg, the expected eggs, and which gender each bred pal needs.
  - Uses your pals, base workers, unhatched bred eggs and, optionally, wild catches.
  - Quick passive sets for common builds (worker, attacker, mount…), plus your own saved sets.
  - **Gender reversers and the Pal Surgery Table:** optionally flip a pal's gender, or add passives at the table within a gold limit. PalScribe reads which implants, reversers and gold you have from the save.
  - Keep several chains active at once. The Chains tab shows each one's progress, and steps tick off by themselves when the result shows up in your save.
  - **Export and import** chains as a short code you can paste in chat, or as a `.json` file.
  - **Team chains:** in a shared world, tick **Share with team** on a chain and everyone with the world's share code sees it and can tick its steps. Each step shows who ticked it.
- **Eggs:** eggs from the breeding farm already know their hatchling's passives, IVs and moves, so PalScribe shows them before you hatch.
- **Paldeck:** capture counts for every species up to 10, with the capture bonus marked at 5.
- **Pal encyclopedia:** every pal, caught or not, on one page each: elements, partner skill with its values at each level (e.g. 30% / 40% / 50% / 60% / 80%), work suitability, active skills, stats with alpha values, and which parent pairs breed it. A **Breed this pal** button opens the planner.
- **Wiki:** search the Palworld Wiki and read its pages inside the app (needs internet).
- **Play together:** a multiplayer world is saved only on the host's PC. The host can share it with a code through their own free Cloudflare relay. PalScribe sets it up from a Cloudflare API token in about 3 minutes (see [relay/README.md](relay/README.md)). Friends paste the code, and their PalScribe keeps a live copy that updates within a couple of minutes of each save. Saves are encrypted end to end.
- **Live and history:**
  - Pages refresh when the game saves.
  - Each save gets a snapshot, so you can see new catches, level-ups and releases.

## Download and play (Windows)

Download `PalScribe.exe` and double-click it. There's nothing to install: no Python, Node or extra downloads. It opens in its own window and finds your Palworld saves by itself.

If your saves are somewhere else (copied from a server, another drive, a backup), use **Choose save folder…** on the first screen. You can pick the `SaveGames` folder, one account folder inside it, or a single world's folder. PalScribe remembers the choice. The Xbox app / Game Pass version stores saves differently and isn't supported yet.

- The first time, Windows may say "Windows protected your PC", because the app isn't code-signed. Click **More info → Run anyway**.
- It needs Microsoft Edge WebView2, which comes with Windows 11 and updated Windows 10. Without it, PalScribe opens in your web browser instead.
- PalScribe only listens on your own computer (127.0.0.1). Your data stays in `%USERPROFILE%\.palscribe`.

## Building the exe

From the repo root, with uv and Node.js installed:

```powershell
powershell -ExecutionPolicy Bypass -File backend/packaging/build.ps1
```

This builds the UI, then packs it with Python and all libraries into `dist/PalScribe.exe` (about 30 MB) using PyInstaller.

## Running from source

You need [uv](https://docs.astral.sh/uv/) and Node.js 20 or newer. Saves are read from `%LOCALAPPDATA%\Pal\Saved\SaveGames` (Steam on Windows). Set `PALSCRIBE_SAVE_ROOT` to use another folder.

```powershell
cd backend
uv run palscribe
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Then open http://localhost:5173. The first load of a world takes about 10 seconds; after that it's cached.

Everything PalScribe saves (history snapshots, active chains, passive sets) stays on your computer in `~/.palscribe`. Set `PALSCRIBE_DATA_DIR` to change that.

## Development

- **Backend:** run the tests with `cd backend; uv run pytest -q`. The tests that use a real save are skipped when there are none on the machine.
- **Frontend:** run the type check with `cd frontend; npm run typecheck`.
- **Docs:**
  - [docs/SAVE-FORMAT.md](docs/SAVE-FORMAT.md): what the save files contain.
  - [docs/BREEDING.md](docs/BREEDING.md): how the solver works.
  - [CLAUDE.md](CLAUDE.md): project conventions.

## Privacy and security

- PalScribe only **reads** your saves; it never writes to them. It works on a copy in a temp folder.
- Everything stays on your PC, in `%USERPROFILE%\.palscribe`. There's no account, analytics or telemetry. The app goes online only for the Wiki tab (palworld.wiki.gg) and, if you use Play together, your own relay.
- The app's server listens on 127.0.0.1 only. It refuses requests from other web sites (Origin and Host checks, against CSRF and DNS rebinding), and its pages have a strict Content-Security-Policy, so wiki pages can't run scripts.
- **Play together:** the save is encrypted on the host's PC with AES-256-GCM before upload. The key exists only in the share code, so the relay (and Cloudflare) store nothing readable. Treat a share code like a password: anyone who has it can read that world, including player names. Stop sharing to make the old code useless; sharing again makes a new one.
- The Cloudflare API token used by "Set up my relay" is sent only to Cloudflare and never saved. Delete it in the Cloudflare dashboard afterwards.
- Shared worlds from friends are checked before they are unpacked: only `.sav` files, size limits, no paths outside the shared folder.

Found a security problem? Please report it privately; see [SECURITY.md](SECURITY.md).

## Credits

- Game data (species, passives, moves and the breeding table), plus the breeding mechanics research, come from [Pal Calc](https://github.com/tylercamp/palcalc) by Tyler Camp (MIT licence; see `backend/src/palscribe/gamedata/data/PALCALC-LICENSE.txt`).
- Pal reference data (elements, partner skills, stats, skills) and the Wiki tab's pages come from the [Palworld Wiki](https://palworld.wiki.gg/), licensed [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The downloaded data in `backend/src/palscribe/gamedata/data/wiki_pals.json` stays under that licence (see `WIKI-LICENSE.txt`).
- Save parsing uses [palworld-save-tools](https://github.com/cheahjs/palworld-save-tools) and [pyooz](https://pypi.org/project/pyooz/).

PalScribe is a fan project. It isn't affiliated with Pocketpair.

## Licence

PalScribe is free software under the [GNU General Public License v3.0](LICENSE): you may use, study, share and change it, and anything you distribute that is based on it must stay under the GPL with its source available. The exe also contains other open-source software, listed with their licences in [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt). Data from Pal Calc (MIT) and the Palworld Wiki (CC BY-SA 4.0) keeps its own licence, as noted under Credits.

Palworld is a trademark of Pocketpair, Inc. PalScribe is a fan-made tool, not affiliated with or endorsed by Pocketpair.

