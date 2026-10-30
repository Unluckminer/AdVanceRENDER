# AdVance media retention and complete ad deletion

## Image lifecycle

1. **Ordinary network ads**: uploads are held only in the temporary Render upload directory before publishing. They are not written to `uploaded_images.content BYTEA`. When Discord successfully receives the ad, AdVance records the Discord attachment URL and deletes its temporary upload. Later manual pushes refresh the attachment URL from a still-live Discord placement; legacy AdVance-owned upload blobs are deleted after a successful refresh.
2. **MAX AutoPublish**: source image bytes are temporarily stored in PostgreSQL before the initial publish, so an app restart during setup does not destroy the pending AutoPublish creative. After the first successful publish, the bytes are promoted to `max_autopublish` retention without an expiry while AutoPublish remains enabled. Disabling AutoPublish switches the campaign back to the published Discord attachment URL and deletes the retained source bytes. Stopping/deleting the campaign also deletes them.
3. **Private Ad checkout**: Stripe fulfillment is asynchronous. Uploads are temporarily persisted for up to seven days so payment webhooks/retries can complete across Render restarts. After checkout fulfillment, the bytes remain available only until the first successful publication (or the seven-day expiry, whichever comes first). Failed/abandoned checkouts are cleaned earlier. After publishing, the campaign uses the Discord attachment URL and AdVance's copy is removed.
4. **Admin broadcast media**: `admin_media_uploads.content BYTEA` remains a separate feature and is not affected by campaign image cleanup. Such admin-uploaded files still count against the PostgreSQL quota until removed by the admin media workflow.

## Delete action

The Ads table's Delete action calls `DELETE /api/campaigns/{campaign_id}`. The endpoint checks creator ownership; regular network ads must also belong to a server the user currently manages. It removes active Discord placements through the bot, deletes report rows and push history, deletes placement and campaign records, clears any campaign-owned uploaded media, and redacts the creative fields from the linked Private Ad order. The Private Ad payment/audit record (for example amount, Stripe session identifier and payment status) remains for billing/accounting traceability; its title, description, badge, creative layout and image references are cleared.

Discord message removal depends on the bot still being in each target server and having permission to delete the message. The database cleanup cannot remotely remove a Discord post if Discord no longer permits the bot to access/delete it.

## Verification performed

- Python compilation: passed.
- `website/app.js` and `website/admin.js` Node syntax checks: passed.
- Isolated SQLite lifecycle test: passed for ordinary media deletion/CDN URL replacement, MAX AutoPublish retention and subsequent cleanup, and Private Ad creative redaction while keeping the audit row.
- The static tests do not connect to live Supabase, Render, Stripe or Discord. A real end-to-end deploy/publish/delete test still requires the user's configured services and credentials.
