# AdVance launch-readiness update — 29 October 2026

## Changes in this build

- Fixed the duplicate column declaration in the admin broadcast schema and added report review state (`open`, `reviewed`, `dismissed`) plus the supporting index/migrations.
- Added admin-only report endpoints and a Reports view. Cases include the reporter, creator, submitted reason, ad copy, creative images, destination, source/target server, channel, message ID, and posted/removed timestamps. Review actions record the admin ID and review time.
- Added a persistent Discord **Report ad** button to published ads. The submitter must explain the concern; own-ad reports are rejected; duplicate reports per reporter/ad are prevented; reports are rate-limited to five per hour per reporter.
- Removed the decorative CTA drawn inside the poster. Real Discord link buttons stay below the artwork. The poster is sent as a dedicated image-only embed (`attachment://advance-ad.png`) while original images are attached separately as a clickable gallery.
- Unified Private Ads with the same Gold branding/text controls, Diamond/MAX poster editor, and MAX destination/auto-publish controls. Retired separate layout presets and italic-word controls; old saved values are normalized for compatibility.
- Made overall text scale work through the browser preview and the server-side image renderer (Gold+ 90–120%; Diamond/MAX also have per-element font controls).
- Added server-side image URL validation and a bounded downloader that rejects local/private IPs, blocks redirects, and limits bytes. The legacy collage helper now uses the same protected downloader.
- Stripe subscription plan-switching now resolves a configured `prod_…` Product ID to a valid `price_…` recurring Price (or produces a specific configuration error), then validates active status, currency, amount, and monthly interval before using it.
- Reduced the PostgreSQL pool maximum from 8 to 3 and pinned the Render Python runtime to 3.12.12 rather than inheriting Render's default Python version.

## Checks run in this environment

- Python syntax: `python -m compileall -q server` — passed.
- Front-end JavaScript syntax: `node --check website/app.js` and `node --check website/admin.js` — passed.
- `render.yaml` YAML parse — passed.
- Isolated SQLite schema/migration test — passed; confirmed no duplicate admin broadcast columns, required report columns/index, report query joins, and duplicate-report conflict behavior.
- The test was intentionally isolated and did not modify any production database.

## Items that still require the real deployment accounts

1. **Render/PostgreSQL:** the supplied Render log reports `InsufficientResourcesError: Your account or project has exceeded the quota` while connecting to PostgreSQL. That is an account/database quota or connection/resource limit, not a failed Python dependency build. Confirm the correct `SUPABASE_DB_URL`, check the Render Postgres/service quota and active connections, and upgrade or free resources if needed. The application does not silently switch to local SQLite because that could split or lose production data.
2. **Stripe:** configure `STRIPE_GOLD_PRICE_ID`, `STRIPE_DIAMOND_PRICE_ID`, and `STRIPE_MAX_PRICE_ID` with the actual monthly `price_…` IDs in the same Stripe mode (test/live) as `STRIPE_SECRET_KEY`. A `prod_…` ID can be resolved only if Stripe exposes a matching active monthly price for the configured amount/currency. The existing plan amounts are Gold €2.99, Diamond €5.99, MAX €7.99. For secure plan changes, also set `STRIPE_BILLING_PORTAL_CONFIGURATION_ID` and allow the three plan prices in the Stripe Customer Portal configuration. Verify the webhook secret and endpoint too.
3. **Admin/security:** set `ADMIN_DISCORD_IDS` to the authorized Discord user ID(s), `TURNSTILE_SECRET_KEY` to the Cloudflare Turnstile secret, and check `TURNSTILE_ALLOWED_HOSTNAMES` against the deployed dashboard hostname.
4. **Discord/OAuth:** confirm `DISCORD_BOT_TOKEN`, OAuth client ID/secret, `DISCORD_REDIRECT_URI`, `API_BASE_URL`, and `WEB_BASE_URL` match the deployed services; then test ad-channel permissions, report submission, and the admin Reports view with a non-admin account and an authorized admin account.
5. **Live release checks not performed here:** this sandbox has no service credentials and does not have the project runtime dependencies installed for a live Discord/Stripe/Postgres integration test. No production deploy or live purchase was made. The static/schema checks above are not a substitute for those account-level smoke tests.

## Suggested smoke test after quota/configuration is corrected

1. Confirm the Render service reaches `/health` and the bot logs in to Discord.
2. Test Gold text sizes at 90%, 100%, and 120%; test Diamond element drag/resize/hide/font controls; test MAX destination URLs and automatic republishing.
3. Publish one ad with one image and one with multiple images; verify the main 16:9 poster is large and the originals are clickable gallery attachments.
4. Submit one test report and a duplicate; verify duplicate/rate-limit behavior and the report details/review actions in the admin dashboard.
5. Test Gold/Diamond/MAX checkout in Stripe test mode, then test hosted plan switching and verify the plan changes only after Stripe confirms the update.
