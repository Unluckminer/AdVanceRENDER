# AdVance — Deploy the current version

## 1. Publish the updated Render project

1. Download `AdVance_REPO_POSTER_WAKEUP_2026-10-09.zip` and extract it into a **new folder**.
2. Open that extracted folder in VS Code. Its root must directly contain `server/`, `website/`, and `render.yaml`.
3. Push that root to the `main` branch of `Unluckminer/AdVanceRENDER` using the PowerShell command supplied in the chat.
4. Render is connected to that repository with auto-deploy enabled. Wait until the new deploy is **Live** and verify `https://advance-iom8.onrender.com/health` reports `token_configured: true`, `bot_ready: true`, and `client_id_matches_bot: true`.

Render build/start commands on the existing service are `pip install -r server/requirements.txt` and `python server/run.py`.

## 2. Wispbyte must run only the relay

Download and extract `AdVance_WISPBYTE_RELAY_WAKEUP_2026-10-09.zip` into the Wispbyte app root. Do not run `server/run.py` or the bot process on Wispbyte.

Start command:

`uvicorn run:app --host 0.0.0.0 --port $PORT`

Set these Wispbyte environment variables:

- `DISCORD_APPLICATION_ID=1555231607432945806`
- `DISCORD_PUBLIC_KEY=<public key from Discord Developer Portal → General Information>`
- `RENDER_URL=https://advance-iom8.onrender.com`
- `RELAY_SECRET=<a long random secret>`
- `KEEPALIVE_MINUTES=10`
- `RENDER_REQUEST_TIMEOUT=8`
- `FORWARD_TIMEOUT_SECONDS=180`

On Render, set `WISPBYTE_RELAY_SECRET` to the exact same value as Wispbyte `RELAY_SECRET`. **Never put `DISCORD_BOT_TOKEN` on Wispbyte.** Keep the token on Render.

## 3. Discord Interactions Endpoint

Discord Developer Portal → General Information → Interactions Endpoint URL:

`https://<YOUR-WISPBYTE-PUBLIC-HOST>/discord/interactions`

Use the real public Wispbyte host, not the Render URL. The relay answers a slash command immediately with a loading response, then wakes Render and forwards the command. If the endpoint still points elsewhere, Render can be asleep and Discord will not wake it.

## 4. Keep server setup after wake-ups

Render Free local storage is ephemeral. To keep ad-channel/admin-role settings and campaign history across spin-downs, create/connect a **durable PostgreSQL database** and set `SUPABASE_DB_URL` on the Render service. After moving to a brand-new empty database, run `/set-up` once per server to seed it. After that, sleeping/waking will not erase it. Do not use Render's Free Postgres for permanent records because that tier expires after 30 days.

## 5. Verify ad creation

After Render is Live, wait for Discord's global slash-command schema to refresh if needed, then test `/ad-create`. It should have headline, ad text, reach, `image1`–`image5`, badge, accent color, CTA and layout directly in the command. Drag images into those attachment fields; Discord modals do not support file attachments.
