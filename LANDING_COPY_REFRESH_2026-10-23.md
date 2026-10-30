# AdVance landing page copy/UI refresh — 2026-10-23

## Scope
- Replaced the landing-page copy with the provided English copy and refreshed the navigation/brand/footer wording.
- Kept all four plan IDs and the existing backend/API, Discord command handlers, Stripe handlers, Turnstile, and server-side validation unchanged.
- The landing and Plans & Billing views still use the same plan comparison-table renderer. Prices, reach multipliers, daily push counts/cooldowns, image limits, and private-ad credits continue to come from the public plan config.
- Updated only visual presentation CSS for a calmer, more minimalist, responsive SaaS layout. Added a mobile Cloudflare badge placement so the badge remains visible near the top on small screens.
- Updated static asset cache-busting version in `website/index.html`.

## Accuracy notes before publishing
1. The supplied copy says `1+` minimum server members, but the current backend/default configuration has a minimum of 50 members. The landing page therefore displays the configured live minimum (currently `50+`) instead of contradicting server-side validation or the copy's own “No fake metrics — live data only” promise.
2. The supplied Gold feature copy describes CTA label/color, bold keywords, adjustable text size and multiple layouts as Gold features. The current Create Ad UI and payload still gate text styling, layout choices and CTA artwork color to Diamond/MAX, and the CTA label is not an editable field. This copy-only update deliberately does not alter feature gates because the task explicitly says not to change logic or validation. Do not publish/charge based on the expanded Gold claims until a separate feature implementation makes the backend, UI and marketing copy agree.
3. A live Cloudflare/Discord/Stripe browser test has not been run from this build environment. This package is a code artifact to deploy to a staging or test environment first.

## Static checks
- `node --check website/app.js` passes.
- ZIP archive integrity check passes after packaging.
