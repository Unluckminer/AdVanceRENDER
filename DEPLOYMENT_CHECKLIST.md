# AdVance – Deployment Checklist

## 1. Discord Developer Portal

OAuth2 → Redirects:

`https://advance-iom8.onrender.com/auth/callback`

Website-OAuth-Scopes:

- `identify`
- `guilds`

Bot-Installations-Scopes:

- `bot`
- `applications.commands`

Für den aktuellen AdVance-Code sind im **Ad-Channel** zwingend nötig:

- Kanal ansehen
- Nachrichten senden
- Links einbetten
- Einladungen erstellen

Der Code prüft zusätzlich, ob `@everyone` den Ad-Channel sehen kann.

## 2. Render

Setzen:

- `API_BASE_URL=https://advance-iom8.onrender.com`
- `WEB_BASE_URL=https://dashboard.advancebot.workers.dev`
- `DISCORD_REDIRECT_URI=https://advance-iom8.onrender.com/auth/callback`
- `SERVE_FRONTEND=0`
- `MIN_MEMBERS=50`

Sowie die geheimen Discord-/Stripe-Werte.

## 3. Netlify

Das Verzeichnis `website/` als statische Website veröffentlichen. Die Datei `website/config.js` zeigt standardmäßig bereits auf die Render-API.

## 4. Erster Server

1. Bot hinzufügen.
2. Sicherstellen, dass der Server mindestens `MIN_MEMBERS` Mitglieder hat.
3. `/ad-adchannel #channel` ausführen.
4. Der Bot meldet konkret fehlende Berechtigungen, falls etwas fehlt.
5. Der Channel muss für `@everyone` sichtbar sein.
6. `/ad-adminrole @Role` optional konfigurieren.
7. `/ad-create` testen.

## 5. Test-Limit

Das Limit steht zentral in `server/app/config.py` und wird über `MIN_MEMBERS` gesteuert.

Produktion:

```env
MIN_MEMBERS=50
```

Zum Testen temporär:

```env
MIN_MEMBERS=5
```

Danach wieder auf `50` setzen.

## 6. Stripe

Für echte Zahlungen müssen Stripe Secret Key und Webhook Secret gesetzt werden. Die Website zeigt keine erfundenen Zahlungszustände.

## Reichweitenlimits

Aktuelle Standardwerte: **Free = 2×**, **Gold = 4×**, **Diamond = 6×** der Mitgliederzahl des Ausgangsservers. Die Werte können über `FREE_MAX_REACH_MULTIPLIER`, `GOLD_MAX_REACH_MULTIPLIER` und `DIAMOND_MAX_REACH_MULTIPLIER` geändert werden.

## Schutz gegen falsche Discord-Credentials

AdVance prüft beim Start und vor dem Website-OAuth-Login, ob `DISCORD_CLIENT_ID` zur ID des laufenden Bots passt. Passt sie nicht, wird kein Login gestartet und die konkrete Konfiguration wird gemeldet.


## Aktueller Bot-Installationslink

`https://discord.com/oauth2/authorize?client_id=1555231607432945806&permissions=2147601409&integration_type=0&scope=bot%20applications.commands`

Dieser Link ist ausschließlich zum Hinzufügen des Bots. Der Website-OAuth-Login verwendet stattdessen `https://advance-iom8.onrender.com/auth/callback`.


## Important: retain setup after Render sleeps

A Render Free web service cannot use a persistent disk. Do not rely on `DB_PATH=data/advance.db` for production configuration on Render Free. Create/connect a durable PostgreSQL database and add `SUPABASE_DB_URL` to the AdVance Render service environment. On the next deploy, initialize `/set-up` once for each participating server; configuration will then live in PostgreSQL across sleep/wake cycles. Render's free Postgres tier expires after 30 days, so do not use that tier for permanent campaign/user history.


### Keep website login persistent

- Set `SESSION_TTL_DAYS=30` in Render (active sessions renew while used).
- Set `SUPABASE_DB_URL` to the Supabase Session Pooler URL (port 5432) and keep `REQUIRE_PERSISTENT_DATABASE=1` on Render. If the URL is missing, production startup now fails clearly instead of falling back to local SQLite. Local development may use SQLite.
- Do not remove `SESSION_SECRET`. Keep all credentials in Render Environment Variables, never in the website or public repository.
