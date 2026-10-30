# AdVance Admin Dashboard setup

## 1. Authorize your Discord account
1. Open Discord → User Settings → Advanced and enable Developer Mode.
2. Right-click your own profile and choose **Copy User ID**.
3. In Render → the AdVance API/bot service → Environment, add `ADMIN_DISCORD_IDS` with your numeric Discord user ID. Multiple admin IDs can be separated by commas.
4. Save and redeploy Render. The admin page will stay locked when the allowlist is empty or your user ID is not in it.

## 2. Publish the static page
Deploy the updated `website/` directory to the same Cloudflare Worker/Assets deployment that serves `dashboard.advancebot.workers.dev`. Include `admin.html`, `admin.css`, `admin.js`, `config.js`, and the `_redirects` update. The admin page is available at `/admin.html` and `/admin`.

## 3. What it can do
- List and search known users (including accounts appearing in sessions, subscriptions, or campaigns), with paging.
- Ban and unban users. A ban is checked on website-protected APIs and main campaign create/start/republish paths.
- Inspect tracked servers and whether they are eligible for an announcement.
- Upload a supported image/video and broadcast to the enabled, non-banned, configured public AdVance channels. The bot rechecks member minimum and live permissions before each send.
- View per-server delivery results and readable failure descriptions.

## 4. Persistence and safety
- Configure a persistent PostgreSQL `SUPABASE_DB_URL` before using admin media uploads, bans, or broadcast history in production.
- Admin authorization is exclusively checked by the backend against `ADMIN_DISCORD_IDS`; hiding the page is not security.
- Global broadcasts only target servers opted in through an enabled AdVance ad channel, never arbitrary Discord channels.
- Media is limited to 24 MB and common image/video types. Discord-specific upload limits and permissions can still cause an individual destination to reject the file.
- Test with a private test server first.

## Live online-member metric (optional)
To show live online/idle/DND counts in Admin, enable **Server Members Intent** and **Presence Intent** on the bot application in Discord Developer Portal, then set these Render variables to `1`:

- `DISCORD_ENABLE_MEMBERS_INTENT=1`
- `DISCORD_ENABLE_PRESENCE_INTENT=1`

If the privileged intents are not enabled, the Admin overview displays `—` and explains the missing configuration rather than claiming there are zero online members. Reach is summed across eligible opted-in servers; the same Discord user in multiple servers may be counted more than once.
