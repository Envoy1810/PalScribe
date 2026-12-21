# Security policy

## Reporting a problem

Please report security problems privately, not in a public issue:
go to the repo's **Security** tab and click **Report a vulnerability**
(GitHub private vulnerability reporting).

Include what you found, how to reproduce it, and which version you used.
Never attach `.sav` files or share codes: they contain player data.

I'll reply as soon as I can. This is a hobby project, so there is no fixed timeline.

## Supported versions

Only the latest release gets fixes.

## Scope

In scope:
- the PalScribe app and its local server (127.0.0.1)
- reading saves and shared worlds (share codes, relay downloads)
- the relay Worker in `relay/` and the one-click relay setup

Out of scope:
- Palworld itself, Cloudflare, or palworld.wiki.gg
- attacks that need someone already running code on your PC
- anyone who has a share code reading that world: that is how sharing works.
  Stop sharing to make an old code useless.

See "Privacy and security" in the README for how the app protects your data.
