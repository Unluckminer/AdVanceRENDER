# AdVance update — Plan cards, support link, and loading states

Date: 2026-10-24

## Changes

- Replaced the plan comparison table renderer with the same four-card plan renderer used on both the landing page and Plans & Billing. Pricing/limits/features continue to come from public plan configuration with the existing built-in fallback catalog.
- Removed obsolete plan-comparison-table CSS from `website/landing-editorial.css` so old table styling does not linger in the stylesheet.
- Added a “Help support the project” card under the landing page plans and under Plans & Billing. It promotes paid plans and inviting the bot; it does not create a separate donation or payment flow.
- Added “Help support the project” under the Cloudflare Turnstile status / security-check footer. It returns to the landing page and scrolls to the support card.
- Added a reusable loading overlay for Discord sign-in and dashboard/workspace navigation, in addition to the existing billing checkout overlay.
- Added a spinner/status message under the Cloudflare Turnstile widget while the script initializes and while the token is verified server-side.
- Replaced the UI's vague “Stripe confirmation received” status with “Verified by Stripe”; a same-plan click displays an informational no-op state, not a success state.
- Changed the webhook's successful response body from `{"received": true}` to `{"ok": true, "status": "processed"}`. Its successful HTTP status remains 2xx, and Stripe subscription synchronization/entitlement logic is unchanged.
- Bumped website asset cache versions in `website/index.html` to `2026.10.24.2` so browsers fetch the updated app and styles.

## Validation performed

- `node --check website/app.js`
- Python compile check across `server/`
- CSS parse check on all website CSS files using tinycss2
- Static checks that old pricing-table renderer references, old “Stripe confirmation received” UI copy, and old `{"received": true}` webhook response are absent
- ZIP integrity check

## Not live-tested

No live Netlify/Render deployment or live Stripe purchase was performed as part of this update. Complete Stripe test-mode flows are still required before enabling live payments. “Help support the project” currently links to plans and the Discord bot invite; it is not a donation checkout.

## Current frontend origin

The project template and current active deployment docs now use `https://dashboard.advancebot.workers.dev` as `WEB_BASE_URL`. Render still hosts the API at `https://advance-iom8.onrender.com`. Update the live Render Environment values and Cloudflare Turnstile allowed hostname to match before testing Stripe/OAuth redirects.
