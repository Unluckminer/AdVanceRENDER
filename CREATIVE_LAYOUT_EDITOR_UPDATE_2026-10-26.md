# AdVance Creative Layout Editor — 2026-10-26

## What changed
- Website Create Ad and Private Ads use one percentage-based poster layout model. On Diamond/MAX the user can drag each poster element, resize it, toggle visibility, and set the font scale for individual text elements. The selected layout is sent to the API and stored with the campaign/private order, then used by the backend PNG renderer.
- Discord `/ad-create` and the new `/adcreate` alias open the same core modal and then a native interactive editor. Discord does not support a drag canvas inside slash-command messages, so the Discord editor uses an element selector, arrow controls, exact X/Y/width/height fields, size/font buttons, hide/show and a “Refresh visual preview” action. The preview is rendered by the same backend renderer as published ads.
- Original uploaded images are attached separately to the final Discord message, where Discord renders them as native clickable images. The created poster remains an image attachment; no fake placeholder artwork is drawn when no ad image is selected.
- Gold keeps the planned limited controls: custom badge/accent, bold selected keywords, 90–120% overall text size and up to two images. Diamond unlocks full position/resize/visibility, per-element font size, 80–160% overall size, bold/italic and layouts. MAX retains all Diamond controls plus individual button URLs and automatic republish every three hours.
- Corrected Private Ad text-size forwarding for Gold and set the backend validation range to 80–160% for Diamond/MAX, 90–120% for Gold.
- Added `creative_layout.font_scale` with numeric bounds, clamping and the same server-side tier check as position/visibility. Existing rows are migrated through the existing JSON column default; missing `font_scale` values normalize to 1.0.

## Validation performed
- `node --check website/app.js`
- `python -m py_compile` for the modified backend modules.
- Layout normalization checks (bounds, custom-plan restriction and font scale) were run separately.
- Database schema/migration and SQL placeholder counts checked.

## Not live-tested
The environment does not have discord.py and database runtime dependencies installed, so the Discord command tree, real Discord attachments and interactions must still be tested after deployment. The Python files compile, but that is not proof of a live Discord session.
