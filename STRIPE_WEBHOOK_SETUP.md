# AdVance — Stripe setup & fulfillment checks

## Required Render environment variables

- `STRIPE_SECRET_KEY`: `sk_test_...` while testing; use `sk_live_...` only when ready to accept real payments. Never put it in the website bundle or GitHub.
- `STRIPE_WEBHOOK_SECRET`: the endpoint signing secret shown by Stripe for the webhook endpoint below (`whsec_...`). This is different from the Stripe API secret key.
- Verify `GOLD_PRICE_CENTS=299`, `DIAMOND_PRICE_CENTS=599`, `MAX_PRICE_CENTS=799` and `STRIPE_CURRENCY=eur`. Also set `FREE_MAX_REACH_MULTIPLIER=2`, `GOLD_MAX_REACH_MULTIPLIER=2.5`, `DIAMOND_MAX_REACH_MULTIPLIER=3` and `MAX_MAX_REACH_MULTIPLIER=3.5`. The starter `.env.example` previously showed Gold reach as 2×; that configuration default has been corrected to 2.5×. Update any existing Render environment variable that still says `GOLD_MAX_REACH_MULTIPLIER=2`. The website renders actual prices and numeric limits from `/api/public/config`.
- `WEB_BASE_URL` must be the public website origin, for example `https://dashboard.advancebot.workers.dev`, with no trailing slash.

## Webhook endpoint

Create a Stripe webhook endpoint pointing to:

`https://advance-iom8.onrender.com/api/stripe/webhook`

Replace the domain if the backend's public Render URL changes. Copy the endpoint-specific signing secret into Render as `STRIPE_WEBHOOK_SECRET`, then redeploy the backend. Do not use the signing secret from Stripe CLI for a deployed endpoint.

At minimum, subscribe the endpoint to these events:

- `checkout.session.completed`
- `checkout.session.async_payment_succeeded`
- `checkout.session.async_payment_failed`
- `checkout.session.expired`
- `customer.subscription.created`
- `customer.subscription.updated`
- `customer.subscription.deleted`

The checkout-session handlers verify actual Stripe status and payment status before granting a plan or fulfilling a paid Private Ad. Signed asynchronous-failure/expired events are saved by Checkout Session ID so the return page can show a terminal error rather than polling forever. Subscription lifecycle events keep cancellations, renewals, past-due state and plan changes synchronized. A browser success URL alone never activates an entitlement.

## Test before going live

1. Use Stripe test mode and a test-mode API key. Configure a test-mode webhook endpoint; test/live credentials and webhook signing secrets are different.
2. Click Gold, Diamond and MAX from the landing page and from Plans & Billing. Complete Checkout with a Stripe test card, return to the site, and confirm that only the paid plan unlocks.
3. Repeat with a declined test card and a canceled Checkout. The old plan must remain unchanged (or a new user remains Free); no private campaign should be queued for a failed payment.
4. Test switching Gold → Diamond → MAX from an active test subscription. Check that the existing subscription is updated and that a failed proration payment does not grant the new plan.
5. Test a paid Private Ad. Before payment it must remain an order only. After the webhook/payment verification it should become a queued campaign, then go live only when the Discord bot and distribution network checks pass.
6. Test an included free Private Ad credit separately. It should consume exactly one credit and create a queued campaign without creating a Stripe Checkout Session.
7. In Stripe's webhook event log, confirm successful 2xx responses and retry failures. Ensure the bot is online and has access to a configured eligible distribution server.

## Important behavior

- Subscription entitlements are synchronized only for Stripe statuses `active` or `trialing` and while the stored period is current. `incomplete`, `past_due`, `unpaid`, `paused` and `canceled` do not unlock premium features.
- Paid Private Ad orders are persisted before Stripe Checkout is created, and webhook/return/recovery processing is idempotent to avoid duplicate campaigns. Failed/expired Checkout Session events are recorded so the user can retry without creating an ad from an unpaid order.
- A paid campaign can be queued after confirmed payment but publishing still depends on the Discord bot, eligible network capacity, channel visibility and permissions. Payment success is not a guarantee of immediate delivery.
- A failed SCA/3-D Secure proration update for an existing subscription returns an error without enabling the higher plan; this code does not falsely mark an unpaid upgrade as successful.
