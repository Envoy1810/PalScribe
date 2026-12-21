# Contributing

Thanks for helping! Bug reports, ideas and pull requests are all welcome.

## Reporting bugs

Use the bug report form under **Issues**. The app's log is at
`%USERPROFILE%\.palscribe\palscribe.log`; it is overwritten each time the app starts,
so copy it right after the problem happens.

**Never attach `.sav` files, decoded saves or share codes.** They contain player names and IDs.

## Pull requests

- Open an issue first for anything bigger than a small fix, so we can agree on the approach.
- See "Running from source" and "Development" in the README.
- Run the tests before you push: `cd backend; uv run pytest -q`.
  For UI changes also run `cd frontend; npm run build`.
- The app must never write to save files.
- User data goes in `~/.palscribe`, never in browser localStorage.
- Labels for species, passives and moves go through `frontend/src/display.ts`.

By contributing you agree that your work is licensed under GPL-3.0-or-later, like the rest of the project.
