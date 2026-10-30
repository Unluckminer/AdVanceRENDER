# AdVance final creator, cooldown and admin update — 2026-10-27

## Creator / Discord artwork
- Normal Create Ad page uses one full-width editor with one plan-tier panel and one Poster Layout Editor; the duplicate private-creative editor is not embedded in the normal campaign form.
- The website preview and Discord image renderer use the same percentage-based `creative_layout` fields: x/y position, width/height, visibility, and per-element font scale. Diamond/MAX may customize layout; Free/Gold cannot elevate their rights by submitting custom layout JSON.
- When no real image URL loads, the Discord renderer hides the image and CTA-art regions and expands uncustomized title/description fields into the available poster width. It never creates the old "ADVANCE COMMUNITY / YOUR NEXT DISCOVERY" placeholder art. If the same placeholder appears after deployment, stop/recreate that old campaign because an already saved campaign may still contain a previously uploaded image URL.
- Uploaded source images continue to be posted as separate image attachments with the generated artwork, so users can click each image inside Discord.
- The `/ad-create` and `/adcreate` aliases are separately declared slash commands; no unsupported `Command.copy()` call exists.

## Cooldown / upload safety
- One account-wide manual cooldown applies to launching a normal ad and to manual republishing. Default cooldowns: Free 180m, Gold 120m, Diamond 90m, MAX 60m.
- Daily manual limits are enforced from `push_events`: Free 3, Gold 10, Diamond 20, MAX 30 in a rolling 24-hour window.
- Website creator preflights `/api/campaigns/cooldown` before upload; `/api/uploads` also enforces it for `purpose=network-ad`; campaign creation/start and bot `/adcreate` independently recheck server-side.
- Website Private Ads pass `purpose=private-ad`, so the paid/credit Private Ad flow is not incorrectly blocked by the normal manual-ad cooldown. Private Ad fulfillment still relies on payment/credit validation.
- Successful normal ad launches and manual pushes count; automatic MAX republishing is tracked separately and does not consume the manual-push quota.

## Admin dashboard
- Overview includes registered users, bans, eligible live servers, campaigns, aggregate reachable audience and online-member count when privileged intents are enabled.
- Aggregate audience is the sum of eligible configured guild member counts; members in multiple guilds can be counted more than once. Online users are deduplicated across connected guild caches.
- The scanning animation accompanies an actual `/api/admin/servers` request and shows current server eligibility reasons.
- To display actual online metrics, enable Server Members Intent and Presence Intent in the Discord Developer Portal, then set `DISCORD_ENABLE_MEMBERS_INTENT=1` and `DISCORD_ENABLE_PRESENCE_INTENT=1` in Render. They default to 0 and online count shows `—` until enabled.

## Validation performed
- Python `compileall` succeeded.
- JavaScript `node --check` succeeded for `website/app.js` and `website/admin.js`.
- YAML parse for `render.yaml` succeeded.
- CSS parsing succeeded for all website stylesheets.
- Static checks verified no `.copy()` alias remains, only one cooldown map is defined, no `YOUR NEXT DISCOVERY` placeholder is present in code, and cooldown/upload routes are wired.
- The current environment does not have `discord.py` installed and no live Render/Discord credentials are available, so the real gateway session, interaction flow, and published message appearance must be checked after deployment.

## Deploy notes
- Deploy the updated backend to Render and the `website/` assets to the existing website host. Use `Strg+F5` after deployment to bypass cached assets.
- Confirm `SUPABASE_DB_URL` points at persistent PostgreSQL. Render `.env` files and secrets must not be committed; use Render Environment for tokens/secrets.
- For admin online counts, follow the privileged-intent notes above. Existing ads that literally stored the old placeholder image URL may need to be stopped and recreated after deploy; new ads with no uploaded artwork render without the left placeholder panel.
