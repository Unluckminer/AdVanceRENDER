# AdVance

AdVance is a Discord advertising network with verified partner-server distribution, a web workspace, campaign analytics, reports, plan enforcement, Private Ads, a Creative Studio and MAX AutoPublish.

## Project layout

- `server/` — FastAPI API, Discord bot, distribution worker, scheduler and Stripe integration.
- `site/public/index.html` — public landing page.
- `site/public/dashboard.html` — authenticated workspace and campaign editor.
- `site/worker.js` — Cloudflare Worker that serves the site and proxies API/auth routes.
- `server/migrations/` — PostgreSQL schema migrations, applied automatically at backend startup.

## Develop / deploy

See [DEPLOY.md](DEPLOY.md) for Supabase, Render, Discord OAuth, Cloudflare and Stripe setup. Copy `.env.example` into your hosting provider's environment configuration; never commit live secrets.

## Current product rules

- Partner/source servers need at least 51 members by default, a configured ad channel, a configured creator role and the required bot permissions.
- All plans have unlimited ad creations per day; plan cooldowns govern public network pushes.
- Private Ads remain in the dashboard and are never distributed to the public network.
- Creative Studio features are available on Diamond and MAX; AutoPublish is MAX-only.
- Reach, image count, premium formatting and publishing eligibility are checked server-side.
