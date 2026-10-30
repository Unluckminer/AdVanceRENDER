# AdVance update — 11 October 2026

## Discord ad creation
- The first `/ad-create` popup now contains only Headline, Ad text and Requested reach.
- Drag-and-drop image attachments remain on the slash-command bar (`image1` through `image5`).
- Premium creative options are visible on the slash-command bar: custom badge, accent color, CTA label, layout, text scale, and comma-separated bold words.
- Gold supports custom badge/accent and Classic/Split layouts; Diamond supports CTA text, every layout, text sizing, and bold words. Server-side validation continues to enforce the plan limits.
- Gold and Diamond tier marks render automatically on the poster, even when a custom badge is also used.
- The Wispbyte relay modal now contains the same three core fields and forwards all selected command options with the original interaction.

## Stripe Sandbox
- Stripe keys are now read with whitespace trimmed and startup logs report only whether secret/webhook keys are present (never their values).
- Added `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` to `render.yaml` as manually supplied Render environment variables.
- Stripe sandbox must still be configured in Render Environment using a secret key from Stripe, not a publishable key. A Supabase database URL does not provide Stripe credentials.

## Validation
- Python source compiles with `py_compile`.
- Website JavaScript passes `node --check`.
- Live Discord integration import/sync could not be run in this environment because `discord.py` is not installed here; Render will sync the slash command when the updated bot starts.
