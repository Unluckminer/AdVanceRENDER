# AdVance — Supabase Free database capacity estimate

Supabase Free advertises a 500 MB database quota per project. The actual account count depends on retained campaign/placement history, reports, billing audit rows, and any binary media that remains in PostgreSQL.

## Metadata-only planning estimate

For planning only, assume one account is associated with two Discord servers and retains:

- one user and subscription row;
- a few sessions;
- two guild/configuration rows;
- a modest number of campaigns, private-order audit rows, placements, push events and reports;
- indexes and normal PostgreSQL row/index overhead.

A rough planning band is **20–50 KB per account**, excluding binary media. Using only 80% of the 500 MB quota (~400 MB) as an operating target gives:

| Estimated metadata per account | Accounts in ~400 MB |
|---:|---:|
| 20 KB | ~20,000 |
| 30 KB | ~13,300 |
| 50 KB | ~8,000 |

This is a planning estimate, not a production benchmark. The real number must be checked against a representative imported database and monitored in Supabase.

## Current AdVance image lifecycle

- **Ordinary network ads:** image files are written to temporary local upload storage only. During publish, Discord receives its own attachment copy. After a successful publish, the campaign stores the Discord attachment URLs and AdVance deletes its local/database source copies. The regular upload path does not create a persistent `uploaded_images.content BYTEA` row.
- **MAX AutoPublish:** when the MAX AutoPublish option is enabled, the upload is temporarily stored in `uploaded_images` so the first publish can recover it after a Render restart. Once the campaign is successfully published, the source bytes are retained with `retention_reason='max_autopublish'` and no expiry while AutoPublish remains active. Turning AutoPublish off, stopping, or deleting the campaign removes those AdVance-owned source bytes; the already-published Discord attachments remain the image source for manual pushes.
- **Private Ad checkout:** Stripe checkout is asynchronous. The creative upload is held temporarily in `uploaded_images` for up to seven days so the webhook/retry flow can create the paid campaign even across a Render restart. On successful fulfillment, the image remains available only until the first publish, when it is switched to Discord attachment URLs and the AdVance copy is deleted. Failed, abandoned or expired checkouts are cleaned automatically. This is temporary checkout persistence, not permanent campaign media retention.
- **Admin broadcast media:** `admin_media_uploads.content BYTEA` is a separate feature and is still stored in PostgreSQL. Admin-uploaded broadcast files therefore count against the 500 MB database quota until removed by the admin media cleanup workflow.
- **Campaign deletion:** the explicit Delete action removes the Discord placements (where bot permissions allow), reports, push history, placement rows, campaign creative and AdVance-owned source-media bytes. Private-order payment/audit identifiers are retained, but the order's creative fields and image URLs are redacted.

## Recommendation

For initial functional testing, Supabase Free can work if the retained media volume is low. The normal ad path no longer keeps uploaded binary images in PostgreSQL after publish. MAX AutoPublish intentionally retains its originals while enabled, and Admin broadcast media remains a separate database consumer. Monitor Database Size, Storage and Egress in Supabase. Keep an independent `pg_dump` backup because Free does not include the Pro plan's automatic daily backups.
