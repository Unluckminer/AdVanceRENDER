# Stripe, plan gating and fulfillment audit — 2026-10-22

## Changes
- Subscription Checkout webhook now retrieves the Stripe subscription and synchronizes entitlements only after a completed session with an accepted payment status. This works even when the customer closes the success page before it can return.
- An expired/inactive Stripe subscription that is still cached as active locally can no longer cause AdVance to start a second monthly subscription silently.
- Missing Stripe Checkout URLs/IDs now produce a clear backend error instead of a dead button.
- Landing-page and Plans & Billing comparison tables use the same public backend catalog for price, reach, cooldown, image count, daily push count and Private Ad allowance.
- Automatic Private Ad republication keeps random partner selection.
- Push/launch operations are serialized per advertiser in the running bot process so simultaneous requests across several campaigns cannot race past the daily push quota.
- Added Stripe setup/test guide with required webhook events and test-mode checks.
- Failed/expired Stripe Checkout sessions are recorded per session and verified by subscription/Private Ad confirmation routes, so failed asynchronous payments return a terminal failure instead of keeping the UI locked forever.
- Subscription async-payment-failed events synchronize the non-entitled Stripe subscription state when available.

## Validation
- `python -m compileall -q server`
- `node --check website/app.js`
- schema/migration, SQL insert placeholder, tier policy and payment-gate source audits
- Stripe failed/expired-session persistence, ownership checks and terminal confirmation responses

## Not verified live
No live Stripe workspace, webhook delivery, real payment instrument or connected Discord session was available in the code-editing environment. Before live use, follow `STRIPE_WEBHOOK_SETUP.md` and test in Stripe test mode.

- Added a persistent `stripe_checkout_failures` table and terminal failure checks in both confirmation routes. Failed async payments and expired Checkout Sessions now produce a clear error state instead of polling forever.
- Fixed a private-credit submit lock not being reset after successful submission and exposed HTTP 401 status to the purchase return handler, avoiding indefinite spinner states for expired login sessions.
