# AdVance Creative System Update — 2026-10-26

## Creative tier contract
- Free: standard design, 1 image, standard buttons.
- Gold: custom badge/accent color, up to 2 images, bold selected keywords, text size 90–120%, 2 Private Ad credits.
- Diamond: all Gold creative controls, up to 5 images, text size 80–160%, bold/italic formatting, Classic/Split/Editorial layouts, custom CTA artwork color, 5 Private Ad credits.
- MAX: all Diamond creative controls, up to 5 images, individual button target URLs and automatic republishing every 3 hours, 5 Private Ad credits.

## Gallery and identity
- The web Create Ad preview renders selected images as a gallery; clicking a preview opens a lightbox.
- Discord campaign posts include the designed AdVance card plus each uploaded original image as a separate attachment, so Discord displays native clickable image attachments.
- The poster keeps the advertiser's Discord avatar/user icon and subscription/custom badge.

## Enforcement
- Website forms send Gold keyword formatting and Gold's limited text-size range.
- API validation enforces Gold 90–120%, Diamond/MAX 80–160%, Gold+ bold keywords, Diamond/MAX italic keywords and advanced layouts, and MAX-only custom URLs/auto-publish.
- `/ad-create` exposes bold keywords from Gold upward and text scale; backend campaign creation validates the tier again.

## Checks
- `node --check website/app.js`
- `python -m py_compile server/app/services.py server/app/web.py server/app/bot.py`

Live Discord delivery, web browser interaction, and database-backed checkout flows still require testing after deployment.
