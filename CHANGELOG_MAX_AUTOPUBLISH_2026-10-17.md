# AdVance MAX automation update — 2026-10-17

- Added MAX-only `/autopublish` toggle for active campaigns, repeating about every 3 hours.
- Added `/ad-push` with server-enforced plan cooldowns (Free 3h, Gold 2h, Diamond 90m, MAX 1h).
- Added MAX-only CTA destination URL to website and Discord `/ad-create`, validated as HTTP(S).
- Added database migrations for CTA destination, auto-publish state, and push timestamps.
- Updated plan copy and command guide.
- Enlarged MAX pricing card into a black, full-width card below the other plans; added responsive feature strip and versioned assets.
- Validation: Python compileall and Node syntax check passed. Live Discord, Stripe, Render and Netlify behavior still requires deployment/testing.

Note: Discord native link buttons do not support custom per-button colors. The selected accent color is reflected in the ad creative; Discord controls the native link button appearance.
