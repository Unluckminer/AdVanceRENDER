# AdVance — Discord Ad Network

AdVance keeps the existing Discord bot logic and the existing Netlify website. Render runs the API and the Discord bot together. Wispbyte runs only the signed HTTP interaction relay needed to show an immediate Discord loading state and wake Render when its free instance is asleep; Wispbyte must not run the bot process or hold the bot token.

## URLs
- Website: https://dashboard.advancebot.workers.dev
- Render API + Discord bot: https://advance-iom8.onrender.com
- OAuth callback: https://advance-iom8.onrender.com/auth/callback
- Discord Application: 1555231607432945806

## Admin dashboard (new)

The standalone admin website is published as `website/admin.html` and can be opened at `https://dashboard.advancebot.workers.dev/admin.html` (or `/admin`). It provides account search, ban/unban, server eligibility visibility, image/video uploads, and global announcements to opted-in AdVance ad channels.

**Authorize admin accounts before opening it:** In Discord, enable Developer Mode (User Settings → Advanced), right-click your account and choose **Copy User ID**. In Render → service → Environment, set `ADMIN_DISCORD_IDS` to the allowed Discord user ID(s), comma-separated for multiple admins, e.g. `123456789012345678`. Save and redeploy. Do not use a username as the value. If this variable is empty, no account can enter the admin dashboard.

To send an announcement, the bot must be connected and each destination must have an enabled AdVance ad channel, meet `MIN_MEMBERS`, and pass current channel permission checks. The global broadcast does not post to arbitrary or disabled channels. Image/video uploads are stored in the configured database; supported formats are PNG/JPG/WEBP/GIF and MP4/WEBM/MOV, up to 24 MB each. Actual Discord upload limits may be lower for some servers.

Ban actions block authenticated website APIs and the main campaign creation/publishing service paths. Unban re-enables access, but users may need to sign in again. Keep PostgreSQL configured for persistence on ephemeral hosting.

## Render start
Build command: `pip install -r server/requirements.txt`
Start command: `python server/run.py`
Health check: `/health`

For wakeable Discord slash commands, Discord Developer Portal → General Information → Interactions Endpoint URL must point to the Wispbyte relay at `https://<YOUR-WISPBYTE-HOST>/discord/interactions`. Render Free sleeps after inactivity and has an ephemeral filesystem; use `SUPABASE_DB_URL` with a durable PostgreSQL database for setup, campaign and upload persistence.

## Required environment
`DISCORD_BOT_TOKEN` must be the bot token for Application `1555231607432945806`.

`DISCORD_CLIENT_ID=1555231607432945806`
`DISCORD_CLIENT_SECRET=<your secret>`
`DISCORD_REDIRECT_URI=https://advance-iom8.onrender.com/auth/callback`
`WEB_BASE_URL=https://dashboard.advancebot.workers.dev`
`API_BASE_URL=https://advance-iom8.onrender.com`
`DB_PATH=data/advance.db`
`UPLOAD_DIR=data/uploads`
`SUPABASE_DB_URL=<durable PostgreSQL connection string>`
`MIN_MEMBERS=50`
`SERVE_FRONTEND=0`
`SESSION_SECRET=<long random secret>`

## Wispbyte relay

Download and extract the separate relay-only ZIP into Wispbyte and run it using `uvicorn run:app --host 0.0.0.0 --port $PORT`. Set `DISCORD_APPLICATION_ID`, `DISCORD_PUBLIC_KEY`, `RENDER_URL`, `RELAY_SECRET` (matching Render `WISPBYTE_RELAY_SECRET`), `KEEPALIVE_MINUTES=10`, and `FORWARD_TIMEOUT_SECONDS=180`. Do not set `DISCORD_BOT_TOKEN` on Wispbyte.

## Discord installation
`https://discord.com/oauth2/authorize?client_id=1555231607432945806&permissions=2147601409&integration_type=0&scope=bot%20applications.commands`

For a normal guild bot installation, **Require OAuth2 Code Grant** must be OFF in the Discord Developer Portal. Website login uses the separate OAuth callback above.

## Features kept
- `/set-up` — Ads Channel + Server Admin Role
- `/ad-create` — ad creation with image attachments
- `/ad-edit start|stop|edit`
- `/ad-vance info|commands`
- `/ad-dashboard`
- `/ad-upgrade`
- `/ad-private`
- existing reach distribution and server readiness checks
- existing Netlify website and image upload flow
- Stripe subscription billing and Private Ad checkout are integrated; follow `STRIPE_WEBHOOK_SETUP.md` before accepting real payments


## Persistent data on Render Free

Render Free web services have an ephemeral filesystem, and their local SQLite database is deleted when the service spins down. To preserve ad-channel/admin-role configuration and campaign history across wake-ups, configure a persistent PostgreSQL database and set the Render environment variable `SUPABASE_DB_URL` to its connection string. This build supports PostgreSQL through `asyncpg`, including the uploaded image bytes from the website, while retaining SQLite for local development. After switching to a new database, run `/set-up` once per server to seed that new database; later wake-ups will not require repeating setup. A Render Free Postgres database expires after 30 days, so use a non-expiring database plan for permanent production data.


## Free persistent data (important for Render Free)

Render Free uses an ephemeral filesystem. Without a persistent database, sessions, setup records, and subscription records can disappear after a restart or spin-down. Follow [FREE_DATABASE_SETUP.md](FREE_DATABASE_SETUP.md) to connect a free PostgreSQL database. No paid Render membership is required.

### Stripe Sandbox checkout

To test purchases, configure `STRIPE_SECRET_KEY` directly in the Render service Environment using the secret key from the same Stripe Sandbox (`sk_test_...`). The Supabase database connection does not configure Stripe. For plan activation after checkout, configure `STRIPE_WEBHOOK_SECRET` from a webhook ending at `/api/stripe/webhook`. Keep both secrets out of GitHub.


## Stripe checkout, subscription activation and Private Ad fulfilment

Read [STRIPE_WEBHOOK_SETUP.md](STRIPE_WEBHOOK_SETUP.md) before switching to live payments. Plans are granted only after a Stripe-confirmed paid Checkout Session and an active/trialing subscription. Paid Private Ads are saved as orders first and become queued campaigns only after Stripe confirms payment; an included plan credit queues without a Stripe charge and consumes one allowance. The signed webhook, return-page confirmation and paid-order recovery worker share idempotent fulfilment checks. This code has passed static/schema validation, but actual test-mode and live-mode Stripe flows still must be run using your Stripe account and a bot-connected eligible network.


### Keep website login persistent

- Set `SESSION_TTL_DAYS=30` in Render (active sessions renew while used).
- Set `SUPABASE_DB_URL` to the Supabase Session Pooler URL (port 5432) and keep `REQUIRE_PERSISTENT_DATABASE=1` on Render. If the URL is missing, production startup now fails clearly instead of falling back to local SQLite. Local development may use SQLite.
- Do not remove `SESSION_SECRET`. Keep all credentials in Render Environment Variables, never in the website or public repository.

### Discord creative editor + Render command startup fix (26 October 2026)

- `/ad-create` and `/adcreate` are registered as separate commands that share the same implementation; no unsupported `Command.copy()` call is used.
- The slash-command form only asks for optional image attachments. Headline, ad text and reach are collected in the short modal. Tier-specific brand/layout settings appear once in the next editor panel, reducing duplicate Diamond controls.
- Free has standard preview/publish; Gold includes badge/accent, bold keywords and constrained text sizing; Diamond has element positioning, size/font controls, hide/show and advanced styles; MAX also has individual target URLs and the Auto-publish toggle.
- See `RENDER_FIX_CREATIVE_UI_2026-10-26.md` for checks and rollout notes.



## Database migration — Supabase

AdVance now uses `SUPABASE_DB_URL`. See [FREE_DATABASE_SETUP.md](FREE_DATABASE_SETUP.md) for the Supabase Session Pooler setup, existing-Postgres-to-Supabase dump/restore steps, the Free plan 7-day pause, and storage limits. See [SUPABASE_CAPACITY_ESTIMATE.md](SUPABASE_CAPACITY_ESTIMATE.md) for the AdVance-specific estimate. The old `DATABASE_URL` environment variable is intentionally ignored.
