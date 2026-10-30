# AdVance Discord Ad, Error Handling & Persistent Login Update — 2026-10-24

## Ad artwork
- Removed the vertical accent rail from the left edge of the generated PNG, which looked like a stray Discord embed stripe.
- Kept the custom accent color functional within the artwork as a horizontal accent marker and an image-frame outline.
- The ad remains an image attachment, not a manually-created Discord embed.
- Removed a duplicate Add Friend button.
- Channel readiness now checks Attach Files, which is required for posting the image attachment.

## User-facing Discord failures
- Raw Cloudflare HTML is never interpolated into the error returned to users.
- Cloudflare Error 1015 / HTTP 429 has a dedicated explanation and links to Cloudflare's guide, Discord API rate limits, rate-limit support, and Discord Support.
- Normal Discord 429s, 403 permission failures, 404s, and other API errors get different short explanations.
- The website can render the known official support links as clickable links in longer-lived error toasts.

## Remembered login
- Removed Discord OAuth's forced `prompt=consent` parameter so returning users are not repeatedly forced through the consent screen.
- Session cookie/DB lifetime is 30 days by default (`SESSION_TTL_DAYS`) and active sessions are extended on use up to a configurable maximum of 90 days.
- The API prefers the localStorage bearer token sent by the frontend and falls back to the cookie, avoiding an expired cookie masking a still-valid token. Logout revokes both the bearer and cookie tokens when they differ.
- `login()` navigates an already-authenticated user to the dashboard rather than starting OAuth again.
- `/health` reports whether `SUPABASE_DB_URL` is configured.

## Important deployment requirement
Set `SUPABASE_DB_URL` to a persistent PostgreSQL database in Render. If the service uses SQLite on an ephemeral filesystem, deploys/restarts can erase sessions and other data; a longer cookie lifetime cannot recover database rows that were lost. Keep `SESSION_SECRET`, `SUPABASE_DB_URL`, Discord credentials, Stripe keys and the Turnstile secret in Render Environment Variables, not source control.

## Validation performed
- Python syntax compilation.
- JavaScript syntax check with Node.js.
- CSS parse check.
- Unit checks for the HTTP 429 / Cloudflare Error 1015 message sanitizer.
- Unit checks that the generated image renderer has no left-edge rail and retains custom accent color in the artwork.
- ZIP archive integrity check.

Live Discord posting, Render deployment and real OAuth/browser persistence still require a live environment and were not simulated as successful.
