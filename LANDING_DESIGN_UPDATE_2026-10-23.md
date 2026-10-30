# AdVance landing design update — 2026-10-23

This update reworks the public landing-page visual design using an original editorial SaaS direction: warm paper and graphite surfaces, a restrained acid-lime accent, mono micro-labels, deliberate grid lines, large readable display type, and a clean product preview. The supplied reference site was used only as visual inspiration; no exported source code, copy, assets, or stylesheets from it were included.

## Changed files

- `website/landing-editorial.css` — new landing-only visual layer scoped to the public marketing surface.
- `website/index.html` — adds the stylesheet and updates cache-busting versions.

## Preserved

- Existing landing-page wording and copy.
- Free / Gold / Diamond / MAX plan definitions and plan comparison table renderer.
- Sign-in and navigation handlers, routes, slash commands, Stripe endpoints, Cloudflare Turnstile gate, and server-side feature validation.
- Dashboard styles and functionality: the new stylesheet limits its visual rules to landing-page selectors and `body` light/dark theme state.

## Deploy

Upload/replace the two changed files and deploy the static website. A hard refresh may be required if a CDN still has older cached assets.

## Validation

Checked stylesheet/link references, JavaScript syntax, Python syntax and package integrity. The environment blocked local Chromium navigation (`ERR_BLOCKED_BY_ADMINISTRATOR`), so a live visual browser test was not available in this run.
