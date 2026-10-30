# AdVance update — 22 October 2026

## Fixed in this build
- Free, Gold, Diamond and MAX are always rendered from a built-in fallback catalog if the backend config endpoint is asleep/unavailable. A partial API catalog is merged with the full four-tier list.
- The pricing grid shows all four plan cards together on desktop; MAX stays visually distinct but no longer spans an entire second row. Layout collapses to two columns on tablet and one on mobile.
- Gold unlocks the complete creative design set: custom badge/accent color, CTA artwork color and label, adjustable text size, bold keywords, and Classic/Split/Editorial layouts. Gold still has 2 images; Diamond/MAX have 5. Custom destination URLs and automatic publishing remain MAX-only. Backend validation and public plan features were aligned with the UI.
- The website honours `ADVANCE_API_URL` from `config.js` and cache-busts static assets.
- The bot no longer hammers Discord after a Cloudflare Error 1015. It logs the distinction from a bad token, closes the discord.py HTTP session and stops retrying so the IP block is not prolonged.

## Important about the Discord connection error
Error 1015 is a temporary Cloudflare rate block on the outbound request path. Code cannot immediately remove an IP block imposed by Discord/Cloudflare. After deploying, let the cooldown pass before starting the bot again. If the same 1015 persists, run the bot worker on a different host/outbound IP. The web API can remain live while the Discord bot is disconnected.

## Deploy
Upload the contents of this ZIP to the existing AdVance repository, replacing the matching files, and let the current hosting provider redeploy. Keep existing environment variables and secrets; do not upload a real `.env` file. Use the server requirements from this package for the backend.
