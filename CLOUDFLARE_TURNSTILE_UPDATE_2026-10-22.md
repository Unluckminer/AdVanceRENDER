# Cloudflare Turnstile dashboard gate — 2026-10-22

## Frontend
- Adds a centered, light Cloudflare Turnstile modal before dashboard routes.
- Successful client-side challenge is validated server-side before the route proceeds.
- Error, expiry, timeout, cancel, and verification failure return to the landing page.
- Adds a compact “Secured by Cloudflare” label to the landing-page header.
- Keeps a session-only verified flag to avoid repeating the widget during the same browser tab session.

## Backend / Render
- Adds `POST /api/turnstile/verify`, using the private `TURNSTILE_SECRET_KEY` environment variable.
- Validates success, action when present, and hostname. Host allowlist defaults to the hostname derived from `WEB_BASE_URL`; optionally configure `TURNSTILE_ALLOWED_HOSTNAMES`.
- If the secret is missing, verification fails closed with 503 and the frontend returns to the landing page.

## Required Render settings
- `TURNSTILE_SECRET_KEY` = the **private secret key** from the Cloudflare Turnstile widget.
- `TURNSTILE_ALLOWED_HOSTNAMES` is optional; if set, use a comma-separated list of the actual public website hostnames, e.g. `dashboard.advancebot.workers.dev`.

The public site key is in `website/app.js` by design; it is not a secret. The private secret is never sent to the browser.
