# AdVance Render + Creative UI hotfix — 2026-10-26

## Render startup crash
- Removed the unsupported `ad_create.copy()` call. `discord.py` application commands are now registered independently as `/ad-create` and `/adcreate`, sharing one validation/launch helper.
- Both command-bar forms are intentionally limited to optional image attachments. Creative fields are entered in the subsequent editor instead of being duplicated between slash options and the Diamond editor.

## Cleaner creation flow
1. `/ad-create` or `/adcreate`: select optional images only (limits are checked against the user plan before opening the form).
2. Modal: headline, ad text, requested reach.
3. Editor: tier-appropriate settings + rendered preview + one final publish action.
- Free gets the standard preview/publish flow.
- Gold gets Brand & text settings (custom badge, accent, basic text size, bold keywords).
- Diamond gets the full layout editor (choose element; move; size; per-element font; hide/show; exact coordinates; reset), brand settings, advanced layout/text settings, and preview.
- MAX gets Diamond controls plus individual destination URLs and an Auto-publish toggle, while preserving existing MAX-only server validation.
- The duplicated creative controls in the Discord slash command form were removed. The editor now distinguishes overall text size from per-element font scale.

## Tier safeguards
- Existing `create_campaign()` server-side plan checks remain the final authority.
- Gold styling is constrained to Gold limits; layout/visibility/per-element editing remains Diamond/MAX; italic/advanced layouts remain Diamond/MAX; custom destination URLs and auto-publish remain MAX-only.
- Both command names call the same preflight checks, including setup, ad-admin permissions, minimum server size, channel permissions, image type and per-plan image count.

## Validation run
- `python -m py_compile server/app/bot.py server/app/services.py` — passed.
- `node --check website/app.js` — passed.
- AST inspection confirms both registered slash commands accept only five optional image fields beyond the interaction; no creative controls remain in the slash-command parameter list.
- Search confirms no `ad_create.copy()` / `adcreate_alias` reference remains.
- ZIP archive test — passed.

## Not live-tested
This environment does not have `discord.py` installed and network package installation is unavailable, so the bot could not be imported against the real Discord SDK or started with the live command tree. After deploying on Render, verify the command sync, open `/adcreate`, refresh the preview, and test one ad each with Free, Gold, Diamond and MAX before wider use.
