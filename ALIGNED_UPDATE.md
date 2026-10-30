# AdVance payment, modal, poster and website fixes — 2026-10-10

## Discord ad creation
- `/ad-create` now opens a real five-field Discord modal for headline, body, reach, badge and premium creative settings.
- Images remain drag-and-drop attachment fields on the initial command because Discord's standard modal text inputs do not support file attachments. Wispbyte preserves those attachment IDs and opens the same modal at the Discord edge.
- Free allows two images; Gold/Diamond allow five. Standard buttons remain free. Gold unlocks badge/accent/split layout. Diamond unlocks custom CTA, all layouts, text-size control and bold keywords.
- Premium style field syntax: `#635BFF | Join Server | split | 1.2 | events, giveaways` (accent, CTA, layout, text scale, comma-separated bold words). Leave it blank for default styling.

## Poster artwork
- Generated artwork is now a large landscape 1920×1080 PNG with images on the left and larger copy on the right.
- Background is `#242429` with white/light-grey type.
- The selected accent color appears on a single left-side rail; the embed itself has no accent border and no duplicate embed author/name.
- The advertiser's Discord avatar and name are drawn inside the poster.
- A default `COMMUNITY` badge is suppressed. A genuinely custom badge only appears when explicitly supplied.
- Free posters show the exact footer `This ad was created free with AdVance.`. Gold/Diamond posters have no watermark.
- Diamond text scale is saved with the campaign, and selected keywords render bold in both network ads and Private Ads.
- Font stack prefers `gg sans` if available. The poster renderer falls back to Inter/Noto Sans if the host does not have the Discord font installed; no font file is bundled.

## Cold starts and configuration persistence
- Wispbyte immediately acknowledges a command interaction, wakes Render, waits for `/health` to confirm the API and bot are ready, then forwards the original interaction.
- A missing/old endpoint or failed backend wake results in an explicit follow-up error rather than silently hanging.
- The relay's default keepalive interval is ten minutes. It is not a 24/7 guarantee if Wispbyte itself sleeps or stops.
- Render Free local SQLite can lose setup/configuration on spin-down. This build supports PostgreSQL through `SUPABASE_DB_URL`, including uploaded image bytes. Configure a durable PostgreSQL database to keep ad channel/admin-role setup across wake-ups.
- The website stores the Discord auth token in both session and local storage as a fallback, but the session row itself must live in the persistent database. Otherwise cold starts can still invalidate old sessions and cause `Not authenticated`.
- The first time you switch to a new empty database, run `/set-up` once per server. After that, saved setup should survive cold starts. Existing SQLite data is not automatically migrated by this code.

## Deployment split
- Render: backend, bot, OAuth and database connection.
- Wispbyte: relay-only (`python -m pip install --user -r requirements.txt && python -m uvicorn run:app --host 0.0.0.0 --port $PORT`), with no `DISCORD_BOT_TOKEN`.
- Discord Developer Portal → General Information → Interactions Endpoint URL must point to `https://<WISPBYTE-HOST>/discord/interactions`, not Render directly.
- Netlify: static website in `website/`, via root `netlify.toml`.

## Stripe Sandbox
- `STRIPE_SECRET_KEY` belongs in Render environment variables and must be the Sandbox secret key beginning `sk_test_`; never use the browser-facing `pk_test_` publishable key.
- Add the Test/Sandbox webhook signing secret (`whsec_...`) to `STRIPE_WEBHOOK_SECRET` in Render.
- Stripe webhook endpoint: `https://advance-iom8.onrender.com/api/stripe/webhook`.
- The website's Discord login session must be valid before checkout. An HTTP 401 `Not authenticated` is AdVance session authentication, while an API-level Stripe 401 is now converted into an actionable secret-key error.


## 2026-10-11 update
- `/ad-create` modal now asks only Headline, Ad text and Requested reach.
- Drag-and-drop image attachments and premium settings are slash-command options: badge, accent color, button label, layout, text scale, and bold words.
- Wispbyte uses the same three-field modal and carries slash-command options to Render.
- Gold/Diamond identity markers render automatically on the poster, beside any custom badge.
- Landscape poster body/footer typography enlarged.
- Render setup documents and `render.yaml` now list `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` as manually supplied secrets. Startup logs report whether those variables exist without logging any key values.
