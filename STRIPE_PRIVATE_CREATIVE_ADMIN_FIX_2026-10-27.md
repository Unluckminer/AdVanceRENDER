# Stripe confirmation, Private Ads creative, admin privacy and promo fix (2026-10-27)

- Existing paid subscription switches now open Stripe Billing Portal's subscription_update_confirm flow. No plan is synced or activated from a website button click. Set three recurring price IDs and the Portal configuration ID in Render; see RENDER_DEPLOY.md. Actual plan is mapped from Stripe's Price ID after webhook/API confirmation.
- Private Ads now render the same live preview and use the same Diamond/MAX layout editor; layout configuration is posted to the existing backend validation/save/fulfillment path. Free/Gold only receive included controls.
- Admin user emails/Discord IDs are masked by default and revealed only by clicking the per-user eye button.
- Removed the public “Still not using our website” follow-up from network target channels. A workspace link is included only in the ephemeral response to the person who created an ad with /adcreate.
- Discord campaign posts remain attachment + buttons, without an Embed wrapper; the large left embed stripe is therefore not reintroduced. Old already-posted messages must be republished to reflect renderer changes.

Tests: Python compileall and JS syntax checks were run. Live Stripe/Discord events require deployment/test-mode verification.


## Required Stripe dashboard setup

In the same Stripe mode as `STRIPE_SECRET_KEY`, create stable recurring prices (monthly) for Gold €2.99, Diamond €5.99 and MAX €7.99. In Stripe Customer Portal configuration, enable subscription updates and allow all three products/prices. Set `STRIPE_BILLING_PORTAL_CONFIGURATION_ID` plus the three `STRIPE_*_PRICE_ID` variables in Render. Without them, active subscribers cannot switch; the API fails closed and does not alter their current plan. New subscription checkout still uses the existing Checkout flow.

The promotional website link now appears only in the ephemeral success message shown to the creator who uses `/adcreate`; it is not posted into partner ad channels.


## Launch-readiness patch (2026-10-29)
- Stripe plan-switch price resolution now accepts a `price_...` ID or a `prod_...` Product ID that has exactly one matching active monthly default price at the configured amount. Prefer `price_...` in Render.
- Discord ad posts render the designed poster as the message image while keeping optional uploaded images as clickable gallery attachments. The decorative in-art CTA was removed; real Discord link buttons remain below the ad.
- Ads now have a persistent Report ad button. Reports are rate-limited, deduplicated per reporter/placement, protected against self-reporting, and appear in the restricted admin dashboard with ad, account, target server/channel, message and reason details.
- `render.yaml` pins Python 3.12 and the PostgreSQL pool has a smaller max connection count. The external DB quota error still requires quota/compute/connectivity remediation in the database provider or Render dashboard.
