# AdVance fixes — 21 October 2026

## Discord ad output
- Campaign messages are sent as the generated `advance-ad.png` attachment with link buttons, not as a Discord embed card.
- Missing or unreachable images fall back to a branded AdVance panel, not a camera placeholder.
- The selected CTA color is drawn directly into the generated ad artwork; the website preview updates when the color picker changes.
- A separate website promo message is sent immediately after each successful ad message using the requested copy.

## Plan rules and pushing
- Tier limits are Free: 1 image / 180-minute manual cooldown; Gold: 2 images / 120 minutes; Diamond: 5 images / 90 minutes; MAX: 5 images / 60 minutes.
- Manual cooldown validation is enforced centrally in `republish_campaign`, so both website push actions and `/ad-push` use the same backend enforcement. Restarting a stopped campaign also checks the cooldown.
- The MAX landing section and four plans are visible, with MAX in a black wide card below the first three plans.
- Existing active subscription upgrades can switch in place to MAX; a scheduled cancellation is cleared rather than sending the user to the old Gold/Diamond-only billing portal flow.

## Legal footer
- Landing page links to Terms of Service, Impressum and Privacy pages.
- The operator name/address/email on the Impressum and the operator contact in Terms/Privacy are still placeholders; real legal details must be supplied before public launch.

## Discord API limitation
Discord link-style buttons do not support arbitrary custom RGB/hex colors. The chosen custom color is therefore applied to the prominent CTA painted into the ad artwork, while actual URL buttons use Discord's supported link-button style. The destination URL remains clickable.

## Validation performed
- `python -m compileall -q server` passed.
- `node --check website/app.js` passed.
- Static schema/insert-count check: campaign schema insert has 22 columns and 22 placeholders.

No live Render, Netlify, Stripe or Discord credentials were available for an end-to-end production test. This archive is source code for deployment; it has not been deployed from this session.
