# AdVance plan update — Free / Gold / Diamond / MAX

This update is based on the AdVance source archive from 2026-10-11. It updates the website's plan cards and the API/Discord plan rules together.

## Included in this package
- Free: €0, 2× reach, 1 image, 3h target cooldown listed in plan data.
- Gold: €2.99/month, 2.5× reach, 2 images, 2 Private Ad credits.
- Diamond: €5.99/month, 3× reach, 5 images, 5 Private Ad credits.
- MAX: €7.99/month, 3.5× reach, 5 images, 5 Private Ad credits.
- Stripe subscription checkout accepts MAX and the subscription webhook grants MAX's 5 Private Ad credits.
- `/ad-create` reach and image-count checks recognize MAX; shared campaign service validates the correct reach multiplier and image limits.
- Plan comparison cards and bot plan summaries show the new tiers; landing page includes a small project-support promotion.

## Important: not every requested MAX capability is implemented by this package
The existing source does not have a per-plan manual-push cooldown enforcement system or a scheduler that automatically re-pushes MAX campaigns every 3 hours. It also does not persist/route arbitrary custom button target URLs or custom button colors as a full end-to-end feature. The plan cards describe the intended package, but those three capabilities must not be treated as live until separately implemented and tested. I have not represented them as completed backend behavior.

## Deploy
1. Download and extract the ZIP.
2. Replace the matching files/folders in the GitHub repository (keep secrets and `.env` files out of GitHub).
3. Commit and push to `main`; Render should redeploy the backend and Netlify should redeploy the website.
4. Verify Stripe webhook endpoint is still configured and receives `customer.subscription.created/updated/deleted` events.
5. Test using Stripe test mode first: Gold €2.99, Diamond €5.99, MAX €7.99, and a `/ad-create` test for each plan.

## Validation performed
- Python `compileall` passed for the server package.
- `node --check website/app.js` passed.

This is a code update package, not proof of a successful live deployment or a completed Stripe end-to-end transaction. Use test mode before live payments.

## MAX automation and creative controls (2026-10-17 follow-up)
- Added `/autopublish campaign_id enabled:true|false`. Only an active campaign created by the invoking user and tied to their current MAX subscription can enable it. The backend scheduler checks every 10 minutes and republishes eligible campaigns after three hours; it disables automation if the creator no longer has MAX.
- Added `/ad-push campaign_id` for a manual republish, with server-side cooldowns: Free 180 minutes, Gold 120, Diamond 90, MAX 60.
- Added a MAX-only custom CTA destination URL to the website campaign builder and Discord `/ad-create`. Only valid HTTP(S) URLs are accepted; without a custom URL, the default AdVance redirect is used.
- The MAX plan is displayed as a large black full-width card below the other tiers, with a dedicated feature strip and responsive layout.
- The accent color customizes the ad artwork. Discord's native link-style buttons do not support arbitrary per-button colors, so their actual button color remains controlled by Discord; the website preview/artwork can reflect the selected accent.

## Deployment notes
- Deploy the whole updated project so `server/app/db.py`, `services.py`, `bot.py`, `web.py`, and the website files stay in sync.
- The new columns are applied through the existing database migrations on startup; keep the persistent `SUPABASE_DB_URL` configured on Render.
- After deploying, verify `/autopublish` and `/ad-push` appear in Discord. If commands are not visible immediately, wait for Discord command sync or restart the bot.
- Use a test server first: create a MAX campaign, enable `/autopublish`, confirm the saved `auto_publish` field, and test a manual push cooldown. The scheduler is not a substitute for monitoring live partner capacity.
