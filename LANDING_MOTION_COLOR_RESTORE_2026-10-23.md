# AdVance colour restoration & smooth motion update — 2026-10-23

## Changes in this complete project
- Restored the established AdVance palette: cool light surfaces and deep navy backgrounds with blue, violet and cyan accents; removed the temporary cream/lime visual direction from the public landing page. The light/dark switch remains available.
- Added a dedicated scroll-reveal initializer in `website/app.js` using IntersectionObserver; visible elements animate as they enter the viewport instead of only animating once on initial page load. It animates landing sections, step cards, plan table, private-ad preview, MAX promo, command entries and footer groups as they enter the viewport.
- Added stagger timing, eased entrances, smooth anchor scrolling, subtle workspace float, responsive hover/press feedback, and reduced-motion support.
- Updated the browser cache-busting versions in `website/index.html`.
- Preserved existing plan data, server-side validation, Discord commands, Turnstile, Stripe routes/webhooks, and billing logic. The JS change is presentation-only.

## Validation
- `node --check website/app.js` passed.
- Python compilation for server files passed.
- CSS parsed with tinycss2 if available.
- Package archive integrity passed.
- No live browser, Discord, Turnstile or Stripe transaction was run.

## Stripe: actions still required before accepting live payments
1. In Render Environment, set `STRIPE_SECRET_KEY` to an `sk_test_...` key first, plus the matching `STRIPE_WEBHOOK_SECRET` (`whsec_...`) for a test-mode endpoint. Never expose either in frontend code or GitHub.
2. Create/verify the Stripe webhook endpoint: `https://advance-iom8.onrender.com/api/stripe/webhook` (replace with the actual backend URL if it changed). Subscribe to `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, `checkout.session.expired`, `customer.subscription.created`, `customer.subscription.updated`, and `customer.subscription.deleted`.
3. Verify Render environment values: `GOLD_PRICE_CENTS=299`, `DIAMOND_PRICE_CENTS=599`, `MAX_PRICE_CENTS=799`, `STRIPE_CURRENCY=eur`, reach multipliers Gold `2.5`, Diamond `3`, MAX `3.5`, and `WEB_BASE_URL=https://advancebot.netlify.app` (or the current real website origin, with no trailing slash).
4. Redeploy backend after secrets/config changes. Confirm webhook test events return 2xx.
5. In Stripe test mode, test Gold, Diamond and MAX purchase buttons on the landing page and Plans & Billing; declined card; cancelled checkout; Gold→Diamond→MAX upgrade; cancel/renewal; paid Private Ad; included free Private-Ad credits. Confirm failed or pending payments never grant premium access or queue a paid ad.
6. Only switch to live credentials and live webhook secret after all test cases pass. The bot must be online and a valid eligible Discord network must exist for a paid Private Ad to publish; a successful charge only queues a campaign, not guaranteed immediate distribution.
