# PalScribe relay

A tiny Cloudflare Worker that lets a host share a Palworld world with friends.
Only the **host** needs one, in their own free Cloudflare account. Friends just paste the share code.

How it works:
- The host's PalScribe zips the world's save files (not Palworld's `backup` folder) and encrypts them with AES-256-GCM. The key is random per shared world.
- It then uploads the encrypted file here, at most once every 2 minutes while the save keeps changing. Uploads need the relay's secret `UPLOAD_KEY`.
- The share code holds the relay address, a random room id and the decryption key. Friends' PalScribe checks the room every 30 s and downloads new versions.
- The relay stores only ciphertext in Workers KV, one value per shared world (about 2 MB).

Fits easily in Cloudflare's free Workers plan, which needs no card: 100,000 requests and 1,000 KV writes a day.

## Set up from PalScribe (about 3 minutes, once)

In PalScribe, open the world list and go to **Play together → Share your worlds**:

1. Click **Open Cloudflare's token page**. Sign up for free first if you have no account; it needs only an email. The token form opens with *Workers Scripts: Edit*, *Workers KV Storage: Edit* and *Account Settings: Read* filled in. If it opens empty, pick the **Edit Cloudflare Workers** template. Create the token.
2. Paste the token and click **Set up my relay**.

PalScribe then uses the Cloudflare API (`palscribe/relay_setup.py`) to:
- create a KV namespace;
- upload the Worker (`backend/src/palscribe/relay/worker.js`) with a random `UPLOAD_KEY`;
- register a workers.dev subdomain if the account has none;
- turn the relay on.

The token isn't stored, so you can delete it in the dashboard afterwards. A brand-new workers.dev address can take a few minutes to get its certificate. PalScribe waits and starts uploading on its own.

## Set up by hand with wrangler

You need Node.js for `npx`, or you can do the same steps in the Cloudflare dashboard.

```sh
cd relay
npx wrangler login                      # approve in the browser
npx wrangler kv namespace create SAVES  # copy the id it prints
cp wrangler.toml wrangler.local.toml    # put that id in wrangler.local.toml
npx wrangler deploy --config wrangler.local.toml
npx wrangler secret put UPLOAD_KEY --config wrangler.local.toml   # paste a long random string
```

`wrangler deploy` prints the address, e.g. `https://palscribe-relay.<you>.workers.dev`.
If your account has no workers.dev subdomain yet, pick one when asked, or in the dashboard under Workers & Pages.

In PalScribe, open the world list. Under **Play together → Share your worlds**, enter the address and the upload key, then click **Share** next to a world and send the code to your friends.

## API

| Method and path | Auth | Purpose |
|---|---|---|
| `GET /v1` | none | `{"service":"palscribe-relay","version":1}` |
| `GET /v1/auth` | upload key | 200 if the key is right |
| `PUT /v1/rooms/<room>` | upload key | store an encrypted world (max 24 MB) |
| `GET /v1/rooms/<room>/meta` | none | `{"version","size"}` of the latest upload |
| `GET /v1/rooms/<room>` | none | the encrypted world; header `x-version` |
| `DELETE /v1/rooms/<room>` | upload key | stop sharing (also removes the team) |
| `PUT /v1/rooms/<room>/team/lock` | upload key | `{"hash"}`: SHA-256 of the room's team key |
| `GET /v1/rooms/<room>/team/meta` | none | `{"version"}`: changes whenever a team record does |
| `GET /v1/rooms/<room>/team` | none | every player's encrypted team record |
| `PUT /v1/rooms/<room>/team/<member>` | team key | replace one player's encrypted record (max 256 KB, 16 players) |

Room ids are random (18 bytes), and the content is unreadable without the key in the share code.

**Team chains** (relay version 2): every player's PalScribe derives a team key from the share code's key with HKDF. The host registers only its SHA-256 hash, so the relay can check writes but can't read or forge them. Anyone with the share code can share and tick chains; only the host can upload the save. Relays set up before version 2 need **Set up my relay** run once more (same address, same share codes).

Tests for the Worker: `node --test relay/test/worker.test.mjs`.
