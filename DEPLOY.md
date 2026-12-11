# AdVance – Deployment

## Ordner
- `server/` Backend + Discord-Bot (Render)
- `site/` Website + Dashboard (Cloudflare Worker), `site/public/index.html` = Landingpage, `dashboard.html` = Dashboard
- `wispbyte/keepalive.py` pingt Render alle 10 Min

## 1. GitHub
Alles in `Unluckminer/AdVanceRENDER` (Branch `main`) hochladen, alte Dateien vorher löschen.

## 2. Supabase
- Session-Pooler-URL (Port 5432) → `SUPABASE_DB_URL`. Tabellen entstehen beim Start automatisch.
- Storage → neuen **öffentlichen** Bucket `ad-media` anlegen.
- Project Settings → API: Project-URL → `SUPABASE_URL`, **service_role**-Key → `SUPABASE_SERVICE_KEY` (nur auf Render, nie ins Frontend/GitHub).

## 3. Render
Build `pip install -r server/requirements.txt`, Start `python server/run.py`, Plan **Starter**.
Variablen siehe `.env.example`. **Geändert:** `DISCORD_REDIRECT_URI` und `FRONTEND_URL` zeigen jetzt auf die Cloudflare-Adresse. Neu: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `TURNSTILE_SITE_KEY`.
Alte Variablen löschen (DB_PATH, SERVE_FRONTEND, *_PRICE_CENTS, *_MULTIPLIER, PRIVATE_AD_*, AD_COOLDOWN_MINUTES, ADS_PER_SERVER_PER_DAY darf bleiben).

## 4. Discord Developer Portal
Redirect hinzufügen: `https://dashboard.advancebot.workers.dev/auth/callback`

## 5. Cloudflare
Im Ordner `site/`: `npx wrangler deploy` (Worker-Name `dashboard`). Alternativ Repo in Cloudflare verbinden, Root-Verzeichnis `site`.
Turnstile-Widget anlegen, Domain `dashboard.advancebot.workers.dev` eintragen: Site-Key → `TURNSTILE_SITE_KEY`, Secret → `TURNSTILE_SECRET_KEY` (beide auf Render).

## 6. Stripe
Webhook `https://advance-iom8.onrender.com/api/billing/webhook`, Events: `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.payment_failed`.

## 7. Wispbyte
`wispbyte/keepalive.py` starten.

## Prüfen
`https://advance-iom8.onrender.com/ready` → `"ready": true` (zeigt fehlende Variablen).
