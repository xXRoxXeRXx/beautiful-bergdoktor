# Beautiful Bergdoktor — A Doctolib Appointment Telegram Notifier

[![License](https://img.shields.io/github/license/xXRoxXeRXx/beautiful-bergdoktor)](LICENSE.md)
[![Python](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Docker](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![Release](https://github.com/xXRoxXeRXx/beautiful-bergdoktor/actions/workflows/release.yml/badge.svg)](https://github.com/xXRoxXeRXx/beautiful-bergdoktor/actions/workflows/release.yml)
[![GHCR](https://img.shields.io/badge/ghcr.io-beautiful--bergdoktor-2496ED?logo=docker&logoColor=white)](https://github.com/xXRoxXeRXx/beautiful-bergdoktor/pkgs/container/beautiful-bergdoktor)

![Beautiful Bergdoktor banner](images/Der_Bergdoktor_banner_with_working_title_and_project_description.jpg)

Monitor multiple [Doctolib.de](https://www.doctolib.de/) doctors for appointment availability and get instant **Telegram notifications** — managed via a built-in **web dashboard**.

> **Based on** [Der BergdoktorBot](https://github.com/mayrs/der-bergdoktorbot-a-doctolib-doctors-appointment-telegram-notifier) by [@mayrs](https://github.com/mayrs).  
> This fork adds a hardened security layer (CSRF protection, SSRF prevention, rate limiting, secret management) and improved error diagnostics on top of the original bot architecture.

---

## Features

- Monitor as many doctors as you like
- Manage doctors, settings and logs via browser dashboard
- All configuration stored in a persistent SQLite database
- Instant Telegram alerts when new appointments open up (with SQLite-backed slot deduplication)
- Single Docker container — bot loop + web interface in one image
- Prebuilt multi-arch images (`linux/amd64`, `linux/arm64`) on GHCR — no local build required
- Update the check interval without restarting the container
- Dashboard secured with username / password + CSRF + rate limiting
- SSRF-safe: only validates and fetches from `*.doctolib.de/.fr/.it` URLs
- Structured error messages (HTTP 403 / 404 / 406 / 429 / 503 mapped to German hints)

## How It Works

```
Docker Container
├── Bot Loop  (every N minutes)
│   └── Checks each doctor, logs result, sends Telegram if new slots are found
└── Flask Web UI  (:8080)
    ├── Dashboard   – overview and quick test
    ├── Doctors     – add / edit / delete / test individual doctors
    ├── Logs        – paginated & filterable run history
    └── Settings    – Telegram credentials, check interval, upcoming days
```

### Telegram Message Preview

```
🏥 Arzttermin verfügbar!
06.03.2026 22:13 Uhr
────────────────────────────

🔴 Kurzfristig · Dr. Müller Orthopädie
📅 3 freie Termine in den nächsten 15 Tagen
🗓 Nächster Termin: 10.03.2026 (in 4 Tagen)
👉 Jetzt buchen

────────────────────────────
🤖 Der BergdoktorBot
```

---

## Quick Start

### Step 1 — Create a Telegram Bot

1. Open [@BotFather](https://web.telegram.org/k/#@BotFather) and send `/newbot` — note the **Token**
2. Create a **private Telegram group**
3. Temporarily enable *Allow Groups* on the bot, add it to the group, then disable again
4. Post any message starting with `/` into the group
5. Visit `https://api.telegram.org/bot<BOT_TOKEN>/getUpdates` and note the **chat_id** (negative number for groups)
6. Test with: `https://api.telegram.org/bot<BOT_TOKEN>/sendMessage?chat_id=<CHAT_ID>&text=Hello`

### Step 2 — Get Doctolib URLs

You do **not** need to be logged in to Doctolib.

1. Go to your doctor's profile on doctolib.de
2. Open browser DevTools (`F12`) → Network tab → filter for `Fetch/XHR`
3. Click **TERMIN BUCHEN** and go through the booking wizard
4. Find the `availabilities.json` request and copy the full URL (**Availabilities URL**)
5. Copy the browser URL of the booking page (**Booking URL**)

Both URLs are entered per doctor in the web dashboard.

### Step 3 — Start the Bot

The bot ships as a prebuilt multi-arch image (`linux/amd64`, `linux/arm64` — e.g. Raspberry Pi) on the GitHub Container Registry:

```
ghcr.io/xxroxxerxx/beautiful-bergdoktor:latest
```

#### Option A — Prebuilt image (no clone, no build)

```bash
mkdir beautiful-bergdoktor && cd beautiful-bergdoktor

# Download the compose file and environment template
curl -fsSL -o docker-compose.yml https://raw.githubusercontent.com/xXRoxXeRXx/beautiful-bergdoktor/main/docker-compose.yml
curl -fsSL -o .env https://raw.githubusercontent.com/xXRoxXeRXx/beautiful-bergdoktor/main/.env.example
nano .env   # set WEB_USER, WEB_PASS, FLASK_SECRET_KEY

docker compose up -d
```

Available image tags:

| Tag | Meaning |
|---|---|
| `latest` | Most recent stable release |
| `X.Y.Z` / `vX.Y.Z` | Exact release version |
| `X.Y` | Latest patch release of a minor version |

> 💡 For reproducible deployments, pin a version (e.g. `:1.2`) in `docker-compose.yml` instead of `:latest`.

#### Option B — Build locally from source

```bash
git clone https://github.com/xXRoxXeRXx/beautiful-bergdoktor.git
cd beautiful-bergdoktor

# Copy and edit the environment file
cp .env.example .env
nano .env   # set WEB_USER, WEB_PASS, FLASK_SECRET_KEY

# Uncomment the `build: .` line in docker-compose.yml, then:
docker compose up -d --build
```

### Step 4 — Open the Dashboard

Open **http://localhost:8080** and log in with the credentials you set in `.env`.

Go to **Settings** to enter your Telegram credentials, then add your doctors under **Doctors**.

---

## Configuration

### `.env` file

For normal deployments, `.env` only needs the deployment secrets below; Telegram credentials, doctors, and schedules are managed in the web dashboard and stored in SQLite.

| Variable | Required | Description |
|---|---|---|
| `WEB_USER` | ✅ | Dashboard login username (no default — must be set) |
| `WEB_PASS` | ✅ | Dashboard login password (no default — must be set, at least 8 characters) |
| `FLASK_SECRET_KEY` | ✅ | Random 64-hex-char string for session signing — generate once with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `WEB_PORT` | — | Port to expose the dashboard on (default: `8080`) |
| `TZ` | — | Time zone for notifications, logs and the meaning of "today" (default: `Europe/Berlin`) |
| `USER_AGENT` | — | Browser identification sent to Doctolib, without quotes (default: a recent Chrome version). Update it if Cloudflare blocks the checks |
| `SESSION_COOKIE_SECURE` | — | Set to `true` when the dashboard is served via HTTPS |
| `TRUST_PROXY_COUNT` | — | Number of reverse proxies in front of the app whose `X-Forwarded-*` headers are trusted (default: `0`). Only set this if the app is reachable exclusively through the proxy |

```bash
# .env example
WEB_USER=<your username>
WEB_PASS=<a strong password>
FLASK_SECRET_KEY=<output of the command above>
WEB_PORT=8080
```

> ⚠️ **Never commit `.env` to git.** It is listed in `.gitignore`.

#### Optional legacy environment fallbacks

When running `notifyDoctolibDoctorsAppointment.py`, database values always take precedence, but the bot falls back to environment variables if the corresponding database entries are empty:

- **Telegram:** `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
- **Window & interval:** `UPCOMING_DAYS` (default: `15`), `INTERVAL_MINUTES` (default: `5`, max. `60`) — only read when the database is first created; afterwards change them in the dashboard
- **Multiple doctors** (used when no active doctors exist in SQLite): `DOCTOR_<N>_AVAILABILITIES_URL` (required per entry), `DOCTOR_<N>_NAME` (default: `Doctor <N>`), `DOCTOR_<N>_BOOKING_URL` (default: `https://www.doctolib.de/`)
- **Single-doctor legacy fallback** (used when neither SQLite nor `DOCTOR_<N>_*` is set): `AVAILABILITIES_URL`, `APPOINTMENT_NAME` (default: `Legacy Doctor`), `BOOKING_URL` (default: `https://www.doctolib.de/`)

### Settings in the Web Dashboard

| Setting | Description | Default |
|---|---|---|
| Telegram Bot Token | Token from @BotFather | — |
| Telegram Chat ID | Group chat ID (negative number) or `@channelname` of a public channel | — |
| Standard-Zeitraum (Tage vorausschauen) | Global default days ahead to check (0 = today only, up to 365; pre-filled for new doctors and used as fallback when no per-doctor value is set) | 15 |
| Check-Intervall | Minutes between checks — applied after the next cycle, no restart needed | 5 |

### Slot Deduplication

To avoid repeated alerts for the same open appointments on every check cycle, the bot tracks previously reported slots in the SQLite `notified_slots` table:

- **Enabled by default** via the `notify_only_new` setting in the SQLite `settings` table (default `'true'`; set to `'false'`, `'0'`, or `'no'` in the database to notify on every cycle even for already-seen slots).
- **Automatic cleanup:** Expired slot entries (dates in the past) are removed before each notification check. Slots that are no longer available are forgotten too, so you are alerted again if they reopen (e.g. after a cancellation). Changing a doctor's Availabilities URL also resets its reported slots.
- **Retry on failure:** Slots are only marked as notified after the Telegram message is delivered successfully, so failed sends are retried on the next cycle.

### Doctor fields in the Web Dashboard

| Field | Description | Required |
|---|---|---|
| Name | Display name shown in Telegram and logs | ✅ |
| Availabilities URL | Full `availabilities.json` URL from DevTools Network tab | ✅ |
| Booking URL | Booking page URL on Doctolib | — |
| Zeitraum prüfen | Per-doctor days ahead to check for slots (0 = today only, up to 365; longer windows are fetched in 15-day blocks, so they need several requests per check; defaults to the global setting) | — |
| Aktiv | Enable or disable without deleting | — |

---

## Docker Commands

```bash
# Start in background
docker compose up -d

# View live logs
docker compose logs -f bergdoktorbot

# Stop
docker compose down

# Update to the newest prebuilt image
docker compose pull && docker compose up -d

# Rebuild after code changes (requires `build: .` in docker-compose.yml)
docker compose build --no-cache && docker compose up -d
```

---

## Releases & Docker Images

Images are built and published automatically by [`.github/workflows/release.yml`](.github/workflows/release.yml):

- **Trigger:** publishing a GitHub Release with a SemVer tag (e.g. `v1.2.3`), or manually via *Actions → Release → Run workflow* (optional `version` input; without it the image is tagged with the branch name and `sha-<commit>` only)
- **Platforms:** `linux/amd64`, `linux/arm64` (QEMU + Buildx)
- **Registry:** `ghcr.io/xxroxxerxx/beautiful-bergdoktor`, authenticated with the built-in `GITHUB_TOKEN`
- **Tags:** `X.Y.Z`, `vX.Y.Z`, `X.Y` and `latest` (pre-releases such as `1.3.0-rc.1` get only their exact version tags and do not move `latest`)
- **Labels:** OCI labels incl. `org.opencontainers.image.source`, so the package is linked to this repository
- **Cache:** GitHub Actions build cache (`type=gha`)

> ℹ️ After the first publish, set the package visibility to **Public** under *Packages → beautiful-bergdoktor → Package settings* so the image can be pulled without logging in.

---

## Project Structure

```
.
├── entrypoint.py                        Single-container entrypoint (bot + web threads)
├── notifyDoctolibDoctorsAppointment.py  Bot runner: checks doctors, deduplicates, sends Telegram
├── checker.py                           Shared Doctolib availability logic + URL validation
├── notifications.py                     Shared Telegram formatting and message delivery
├── models.py                            Shared domain dataclasses (Doctor, CheckResult)
├── database.py                          SQLite layer (doctors, logs, settings, notified_slots)
├── web/
│   ├── app.py                           Flask application factory and blueprint registration
│   ├── auth.py                          Login/logout routes and brute-force rate limiting
│   ├── dashboard.py                     Dashboard overview and manual test-check route
│   ├── doctors.py                       Doctor CRUD and per-doctor test routes
│   ├── logs.py                          Paginated & filterable run logs view
│   ├── settings.py                      Settings management routes
│   ├── security.py                      CSRF protection and authentication decorators
│   ├── helpers.py                       Shared web parsing and validation helpers
│   └── templates/                       Jinja2 HTML templates (dark mode UI)
├── Dockerfile                           Single image for bot and web
├── docker-compose.yml                   One service, one volume (uses the prebuilt GHCR image)
├── .github/workflows/ci.yml             Syntax check + Docker build/run smoke test
├── .github/workflows/release.yml        Multi-arch image build & publish to GHCR on release
├── .env                                 Local config — not committed to git
└── .env.example                         Template for new deployments
```

---

## Security

This project has been security-audited and hardened against:

| Risk | Mitigation |
|---|---|
| Default credentials | App refuses to start if `WEB_USER`, `WEB_PASS` or `FLASK_SECRET_KEY` are empty, too short or a published example value |
| CSRF | All state-changing routes protected with `hmac.compare_digest` token |
| SSRF | Only HTTPS URLs to `*.doctolib.de/.fr/.it` are accepted and fetched |
| Timing attacks | Login uses `hmac.compare_digest` for both username and password |
| Session fixation | Session is cleared and re-created on every successful login |
| Secret exposure | Bot token is never pre-filled in HTML; only replaced if user submits a new value |
| Brute force | 5 login attempts per IP per 60 seconds; HTTP 429 on excess |
| Key persistence | `FLASK_SECRET_KEY` read from env — sessions survive container restarts |
| SQL injection | All DB queries use parameterized statements via `sqlite3` |

---

## Troubleshooting

| Problem | Solution |
|---|---|
| Dashboard not reachable | Check `WEB_PORT` in `.env` and that the container is running |
| App refuses to start | `WEB_USER`, `WEB_PASS`, and `FLASK_SECRET_KEY` must all be set in `.env` (own values, password ≥ 8 and secret key ≥ 32 characters) — see `docker compose logs bergdoktorbot` |
| No Telegram notifications | Verify Token and Chat ID in the dashboard Settings |
| HTTP 406 / 403 error for a doctor | The `availabilities.json` URL may have expired — re-capture from DevTools |
| "Von Cloudflare blockiert (HTTP 403)" | Doctolib's bot protection refused the request before it reached Doctolib; re-capturing the URL is unlikely to help. Set `USER_AGENT` in `.env` to the value of a current browser and recreate the container (`docker compose up -d`), turn off any VPN/proxy, try another network, and increase the check interval. The container log shows the response details |
| HTTP 429 error | Doctolib is rate-limiting your IP — increase the check interval |
| Bot loop not starting | Run `docker compose logs bergdoktorbot` and check for Python errors |

---

## Credits & Source

**Beautiful Bergdoktor** is a hardened fork of **Der BergdoktorBot**:

- 🔗 **Original project:** [mayrs/der-bergdoktorbot-a-doctolib-doctors-appointment-telegram-notifier](https://github.com/mayrs/der-bergdoktorbot-a-doctolib-doctors-appointment-telegram-notifier)
- 👤 **Original author:** [@mayrs](https://github.com/mayrs)
- 📄 **License:** MIT — see [LICENSE.md](LICENSE.md)

---

## Disclaimer

This tool is for personal use only. Please respect Doctolib's terms of service and do not overload their servers. The authors are not responsible for any misuse.

---