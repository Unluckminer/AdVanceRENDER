# AdVance — Deployment

AdVance besteht aus drei Teilen:

- `server/`: FastAPI-Backend, Discord-Bot, Verteilung, Stripe und PostgreSQL-Zugriff (Render).
- `site/`: Landingpage, Dashboard und Cloudflare-Worker als First-Party-Proxy.
- `server/migrations/`: Datenbankschema; neue Migrationen werden beim Backend-Start automatisch angewendet.

## 1. Supabase vorbereiten

1. Lege ein Supabase-Projekt an.
2. Erstelle einen öffentlichen Storage-Bucket namens `ad-media` (die Anzeigenbilder müssen in Discord und auf Partner-Servern erreichbar sein).
3. Verwende die Session-Pooler-Verbindung als `SUPABASE_DB_URL` und ergänze `sslmode=require`, falls es in der gelieferten Verbindungszeichenfolge fehlt.
4. Hinterlege Projekt-URL und `service_role`-Key als `SUPABASE_URL` und `SUPABASE_SERVICE_KEY`. Der Service-Key gehört ausschließlich in Render-Umgebungsvariablen und niemals in GitHub oder die Website.

Die Migrationen `001_init.sql`, `002_media_clicks.sql` und `003_requested_reach.sql` laufen beim Backend-Start automatisch. `003_requested_reach.sql` ergänzt das frei wählbare Reichweitenziel bestehender Anzeigen.

## 2. Backend auf Render

Das Repository enthält `render.yaml`. Alternativ:

- Build command: `pip install -r server/requirements.txt`
- Start command: `python server/run.py`
- Laufzeit: Python 3.12.8 (siehe `render.yaml`)
- Für den dauerhaft laufenden Discord-Bot einen Always-on-Service verwenden. Ein Keepalive-Ping ist bei einem Always-on-Service nicht erforderlich.

Lege die Variablen aus `.env.example` in den Render-Environment-Einstellungen an. Wichtig sind insbesondere:

- Datenbank: `SUPABASE_DB_URL`
- Discord: `DISCORD_BOT_TOKEN`, `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_REDIRECT_URI`
- Website/Proxy: `FRONTEND_URL`, `BACKEND_URL`
- Session-Sicherheit: `SESSION_SECRET`
- Uploads: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_BUCKET`
- Cloudflare Turnstile: `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY`
- Stripe: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_GOLD_PRICE_ID`, `STRIPE_DIAMOND_PRICE_ID`, `STRIPE_MAX_PRICE_ID`
- Admin: `ADMIN_DISCORD_IDS` (kommagetrennte Discord-IDs)

`MIN_MEMBERS` steht standardmäßig auf `51`. `ADS_PER_SERVER_PER_DAY=3` begrenzt die Zahl öffentlicher Fremdanzeigen pro Partner-Server und Tag; die beworbenen Nutzerpläne selbst haben laut Tarifmodell keine Tagesgrenze für eigene Anzeigen. `REACH_HARD_CAP_FACTOR` ist optional und standardmäßig nicht gesetzt.

## 3. Discord Developer Portal

1. Lege die Redirect-URL `https://dashboard.advancebot.workers.dev/auth/callback` im OAuth2-Bereich fest (oder verwende deine eigene Worker-Domain).
2. Lade den Bot mit den Scopes `bot` und `applications.commands` ein.
3. Benötigte Bot-Rechte in den konfigurierten Werbekanälen: View Channel, Send Messages und Embed Links.
4. Hinterlege die tatsächlich verwendete Invite-URL in `BOT_INVITE_URL`.

Der Bot synchronisiert die Slash-Commands beim Start. Änderungen an Commands benötigen daher einen Backend-Neustart bzw. einen neuen Render-Deploy.

## 4. Cloudflare Website und Dashboard

1. Öffne den Ordner `site/` als Wrangler-Projekt.
2. Prüfe `BACKEND_URL` in `site/wrangler.jsonc` und setze dort die tatsächliche Render-URL ein.
3. Deploye aus diesem Ordner mit `npx wrangler deploy`.
4. Trage die Worker-URL in Render als `FRONTEND_URL` ein und verwende dieselbe URL als Discord-OAuth-Redirect-Basis.
5. Erstelle ein Turnstile-Widget für die öffentliche Domain und setze Site-Key und Secret-Key in Render.

Der Worker liefert die statischen Dateien aus `site/public/` aus und leitet `/api/*` und `/auth/*` an Render weiter. So laufen Login und Session-Cookie auf derselben Website-Domain.

## 5. Stripe

Erstelle wiederkehrende EUR-Preise und trage deren Price-IDs in Render ein:

- Gold: `€2.99 / month`
- Diamond: `€5.99 / month`
- MAX: `€7.99 / month`

Webhook-Endpunkt: `https://advance-iom8.onrender.com/api/billing/webhook` (durch die tatsächliche Render-URL ersetzen). Aktiviere mindestens diese Events:

- `checkout.session.completed`
- `customer.subscription.created`
- `customer.subscription.updated`
- `customer.subscription.deleted`
- `invoice.payment_failed`

Planwechsel werden erst angewendet, wenn Stripe sie über den Webhook bestätigt. Die Billing-Portal-Konfiguration ist optional; trage sie als `STRIPE_BILLING_PORTAL_CONFIGURATION_ID` ein, wenn du eine eigene Portal-Konfiguration verwendest.

## 6. Funktionsprüfung

1. `https://DEIN-BACKEND/health` sollte `{"ok":true}` zurückgeben.
2. `https://DEIN-BACKEND/ready` zeigt `ready` und fehlende Umgebungsvariablen. `ready: true` setzt Datenbank, Discord-Bot und alle Pflichtvariablen voraus.
3. Melde dich auf der Worker-Website über Discord an.
4. Öffne im Dashboard **Server**, wähle Werbekanal und AdVance-Adminrolle und speichere. Der Backend-Check prüft die Bot-Rechte erneut.
5. Teste eine Anzeige zuerst als Entwurf, anschließend mit **Save & publish**. Prüfe danach Veröffentlichungen und Klicks in **Statistiken**.
6. Teste Stripe mit Test-Price-IDs und einem Stripe-Testmodus-Webhook, bevor du Live-Zahlungen aktivierst.

## 7. Tarifregeln

| Plan | Preis | Reichweite | Cooldown | Bilder | Zusätze |
|---|---:|---:|---:|---:|---|
| Free / Fair Trades | €0 | 2× | 3 Stunden | 1 | Standardlayout |
| Gold | €2.99 | 2.5× | 2 Stunden | 2 | Textgröße, Private Ads |
| Diamond | €5.99 | 3× | 90 Minuten | 5 | Creative Studio, Textstil, Headline-Position, Marken- und CTA-Farben |
| MAX | €7.99 | 3.5× | 1 Stunde | 5 | Alle Diamond-Funktionen, AutoPublish |

Die Tarifregeln werden im Backend geprüft. Änderungen am Frontend allein gewähren keine Premium-Funktion.
