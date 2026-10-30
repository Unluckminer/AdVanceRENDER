# AdVance – verbindliche Hosting-/OAuth-Konfiguration

AdVance nutzt drei Rollen:

- **API + Discord-Bot:** Render → `https://advance-iom8.onrender.com`
- **Website / Workspace:** Netlify → `https://dashboard.advancebot.workers.dev`
- **Signed Discord Interaction Relay:** Wispbyte → `https://<YOUR-WISPBYTE-PUBLIC-HOST>/discord/interactions` (required to wake a sleeping Render Free service)

Die beiden URLs erfüllen unterschiedliche Aufgaben. Die Website spricht die API an; der Discord-OAuth-Callback geht an die API.

## 1. Discord Developer Portal – OAuth2

Unter **OAuth2 → Redirects** exakt diese URL eintragen:

`https://advance-iom8.onrender.com/auth/callback`

Keine zusätzliche Slash-Zeichen oder andere Domain verwenden.

Für den Website-Login werden die Scopes `identify` und `guilds` verwendet.

## 2. Website ↔ API

Die Website enthält standardmäßig:

```js
window.ADVANCE_API_URL = "https://advance-iom8.onrender.com";
```

`WEB_BASE_URL` bleibt:

`https://dashboard.advancebot.workers.dev`

## 3. Bot-Installationslink

Die Bot-Installation ist **kein Website-Login** und braucht deshalb keinen `redirect_uri` und keinen `response_type=code`. Discord beschreibt die Bot-Autorisierung als callback-losen Flow. urlDiscord OAuth2-Dokumentationhttps://discord.com/developers/docs/topics/oauth2

AdVance nutzt im Projekt daher einen separaten Bot-Link mit `bot` + `applications.commands`.

## 4. Login-Fluss

1. Website öffnet `https://advance-iom8.onrender.com/auth/login`.
2. Render startet den Discord-OAuth-Flow.
3. Discord sendet den Code an `https://advance-iom8.onrender.com/auth/callback`.
4. Render tauscht den Code serverseitig gegen das Discord-Token aus.
5. Render erstellt ein kurzlebiges Login-Ticket.
6. Der Browser geht zurück zu `https://dashboard.advancebot.workers.dev`.
7. Die Website tauscht das Ticket ein und erhält die Session.

## 5. Häufigster OAuth-Fehler

**„Ungültige redirect_uri“** bedeutet, dass die an Discord gesendete Redirect-URL nicht mit einer im Developer Portal registrierten URL übereinstimmt.

Für dieses Projekt muss die Redirect-URL sein:

`https://advance-iom8.onrender.com/auth/callback`

Zusätzlich müssen `DISCORD_CLIENT_ID` und `DISCORD_CLIENT_SECRET` aus derselben Discord Application stammen wie der Bot.

## Reichweitenlimits

Aktuelle Standardwerte: **Free = 2×**, **Gold = 4×**, **Diamond = 6×** der Mitgliederzahl des Ausgangsservers. Die Werte können über `FREE_MAX_REACH_MULTIPLIER`, `GOLD_MAX_REACH_MULTIPLIER` und `DIAMOND_MAX_REACH_MULTIPLIER` geändert werden.

## Schutz gegen falsche Discord-Credentials

AdVance prüft beim Start und vor dem Website-OAuth-Login, ob `DISCORD_CLIENT_ID` zur ID des laufenden Bots passt. Passt sie nicht, wird kein Login gestartet und die konkrete Konfiguration wird gemeldet.


## Aktueller Bot-Installationslink

`https://discord.com/oauth2/authorize?client_id=1555231607432945806&permissions=2147601409&integration_type=0&scope=bot%20applications.commands`

Dieser Link ist ausschließlich zum Hinzufügen des Bots. Der Website-OAuth-Login verwendet stattdessen `https://advance-iom8.onrender.com/auth/callback`.
