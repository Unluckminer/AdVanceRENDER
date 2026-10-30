# AdVance Website + Creative + Billing Update — 2026-10-22

## Pricing consistency
- The landing-page plans container is switched from its old multi-column card grid to a full-width block so the comparison table spans the entire section.
- One shared four-plan comparison table is rendered on the landing page and Plans & Billing.
- Current visible monthly plans: Free, Gold (€2.99), Diamond (€5.99), MAX (€7.99).
- The table includes reach multiplier, manual cooldown, image limit, disclosed manual pushes/24h (Free 3 / Gold 10 / Diamond 20 / MAX 30), creative design, button options, automated republishing, and free Private Ad credits.

## Create Ad tiers
- Gold controls: custom badge and accent/embed color; 2-image limit.
- Diamond controls: Gold benefits, layout, text-scale, bold/italic formatting, CTA color on the generated ad artwork, and up to 5 images. Discord native link-button hex colors are not customizable; the chosen color is rendered into the ad artwork.
- MAX controls: Diamond benefits, optional individual URLs for Visit Server / Join Server / Add Friend, plus automatic republishing every 3 hours. Backend validation enforces the tier gates.
- Launch button now takes a full-width row below the creative controls.
- `/ad-create` exposes corresponding creative fields; tier checks stay centralized in `create_campaign`.

## Billing feedback
- Buying/switching/opening the billing portal shows a blocking pale overlay and spinner.
- Successful direct subscription changes and Stripe return pages show a drawn check; failed checkout/portal starts or canceled checkout show a drawn cross.
- The Stripe webhook restores italic text choices for paid Private Ads.

## Validation
- JavaScript syntax checked with `node --check`.
- Python modules syntax checked with `python -m compileall`.
- Deployment/Discord/Stripe live transactions have not been run from this environment.
