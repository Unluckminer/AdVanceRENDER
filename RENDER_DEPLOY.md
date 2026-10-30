# AdVance — Render backend

Render runs the real Discord bot and FastAPI backend; Netlify serves the frontend. Wispbyte is required as a separate signed HTTP interaction relay if Discord commands must wake a sleeping Render Free service.

Render service: https://advance-iom8.onrender.com

- Build: `pip install -r server/requirements.txt`
- Start: `python server/run.py`
- Health: `https://advance-iom8.onrender.com/health`

The Render service must have the correct `DISCORD_BOT_TOKEN`, `DISCORD_CLIENT_ID=1555231607432945806`, `DISCORD_CLIENT_SECRET`, `SESSION_SECRET`, and `WISPBYTE_RELAY_SECRET`. The bot token stays on Render, never on Wispbyte.

Render Free can spin down after inactivity and has an ephemeral filesystem. For settings and campaign history to survive wake-ups, configure a durable PostgreSQL database and set `SUPABASE_DB_URL`. Run `/set-up` once per participating server after the database is first initialized.

Discord Developer Portal → General Information → Interactions Endpoint URL must point to the Wispbyte relay at `https://<YOUR-WISPBYTE-HOST>/discord/interactions`. Keepalive improves cold-start experience but does not guarantee 24/7 uptime. An always-on paid worker/service is the production option for guaranteed uptime.

## Stripe Sandbox / test checkout

Stripe credentials are separate from the Supabase database connection. In Render Dashboard → AdVance web service → Environment, add:

- `STRIPE_SECRET_KEY` = the **secret key** from the same Stripe Sandbox (starts with `sk_test_`; never use the publishable `pk_test_` key).
- `STRIPE_WEBHOOK_SECRET` = the signing secret for a Stripe webhook pointing to `https://advance-iom8.onrender.com/api/stripe/webhook` (normally starts with `whsec_`). Configure at least `checkout.session.completed` and `customer.subscription.updated` / `customer.subscription.deleted` as applicable.

Save changes so Render restarts the service. Do not commit actual Stripe keys to GitHub or paste them into chat. The web app returns “Stripe is not configured yet” when `STRIPE_SECRET_KEY` is missing from the Render service environment.


## Discord startup error 429 / Cloudflare 1015

A response containing the HTML title `Access denied | discord.com used Cloudflare to restrict access` is a temporary rate block on the outbound Discord request path, not the usual invalid-token error. This build stops retrying after that specific error and closes the discord.py HTTP session so a restart loop does not keep extending the block. Wait for the cooldown before restarting the service. If a single new start still returns Error 1015, use a bot worker with a different outbound IP/hosting provider; code cannot override a Cloudflare IP block.

The API now also answers `HEAD /` with HTTP 200. Render should use `/health` as `healthCheckPath`; the extra HEAD response is a compatibility safeguard against host probes that target `/`.


### Cloudflare Turnstile dashboard gate

Set `TURNSTILE_SECRET_KEY` in Render → Environment using the **secret key** from Cloudflare Turnstile. Never put that private key in `website/config.js`, `app.js`, HTML, or GitHub. The public site key is embedded in the frontend. The default allowed hostname is derived from `WEB_BASE_URL`; optionally set `TURNSTILE_ALLOWED_HOSTNAMES` to a comma-separated list of permitted website hostnames (for example `dashboard.advancebot.workers.dev`). After setting the secret, redeploy/restart the Render service.


### Keep website login persistent

- Set `SESSION_TTL_DAYS=30` in Render (active sessions renew while used).
- Set `SUPABASE_DB_URL` to the Supabase Session Pooler URL (port 5432) and keep `REQUIRE_PERSISTENT_DATABASE=1` on Render. If the URL is missing, production startup now fails clearly instead of falling back to local SQLite. Local development may use SQLite.
- Do not remove `SESSION_SECRET`. Keep all credentials in Render Environment Variables, never in the website or public repository.

## Live online-member metric (optional)
To show live online/idle/DND counts in Admin, enable **Server Members Intent** and **Presence Intent** on the bot application in Discord Developer Portal, then set these Render variables to `1`:

- `DISCORD_ENABLE_MEMBERS_INTENT=1`
- `DISCORD_ENABLE_PRESENCE_INTENT=1`

If the privileged intents are not enabled, the Admin overview displays `—` and explains the missing configuration rather than claiming there are zero online members. Reach is summed across eligible opted-in servers; the same Discord user in multiple servers may be counted more than once.


## Final creator, cooldown and admin update — 2026-10-27

- The website Create Ad screen uses one full-width plan-aware editor; the duplicated Private Ads creative editor is not embedded in the regular campaign form. The `/ad-create` and `/adcreate` slash-command aliases are registered separately.
- The Discord renderer does not draw the old `ADVANCE COMMUNITY / YOUR NEXT DISCOVERY` fallback panel when no real image can be loaded. The default accent strip is also hidden in text-first ads; the headline/body expand to the available width. Existing campaigns that stored an old placeholder as an actual image URL may need to be stopped and recreated.
- Account-wide manual cooldown and rolling 24-hour limits apply both to new regular-ad launch and manual republish. The website image upload endpoint also rejects `purpose=network-ad` uploads while cooldown is active; Private Ads use `purpose=private-ad` and their separate checkout/credit workflow.
- Admin overview has aggregate reachable audience and, when privileged intents are enabled, deduplicated online member counts. The Scan servers control executes a live server-status request and shows a scanning animation. See `ADMIN_DASHBOARD_SETUP.md` for the privileged-intent setup.

## Stripe plan switching (mandatory for existing subscribers)

To prevent plan changes without an explicit Stripe confirmation, create stable recurring monthly prices for Gold (€2.99), Diamond (€5.99), and MAX (€7.99) in the same Stripe mode as `STRIPE_SECRET_KEY`. Add all three products/prices to the Stripe Customer Portal configuration's allowed subscription-update products and enable price switching. Set these Render environment variables:

- `STRIPE_GOLD_PRICE_ID=price_...`
- `STRIPE_DIAMOND_PRICE_ID=price_...`
- `STRIPE_MAX_PRICE_ID=price_...`
- `STRIPE_BILLING_PORTAL_CONFIGURATION_ID=bpc_...`

When a paid subscriber chooses a different tier, AdVance redirects to Stripe's hosted confirmation flow. It does not edit the local plan on a button click. The subscription-update webhook identifies the new plan from the actual Stripe price ID and updates permissions only when Stripe reports the subscription active/trialing. If these variables or the portal configuration are missing, switching fails closed with a setup error instead of silently changing the plan.
