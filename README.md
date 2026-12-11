# Bizentrix Endpoint Manager

Monitor the health of internal web applications, keep a daily checklist, store credentials in an encrypted vault, and export reports.

**Stack:** Django 5 + DRF + SimpleJWT + Celery (backend) · React 19 + TypeScript + Tailwind 4 + Vite (frontend).

## Features
- **Dashboard** – status counts, 14-day trend, 24h uptime / latency, failing endpoints, SSL expiry warnings.
- **Websites** – CRUD, filters, manual "check now", manual status override, per-site history. Admin passwords stored encrypted.
- **Automatic monitoring** – Celery beat runs every minute and checks each site whose interval has elapsed; JSON health payloads (`status: down`, `healthy: false`) are honoured, SSL expiry is tracked, *Under Maintenance* is preserved.
- **Daily checklist** – per-date sheet, record or correct status (no future dates).
- **Reports** – daily/weekly/monthly/working/failed/maintenance/history as Excel or PDF.
- **Excel import** – dry-run preview, then confirm; never overwrites existing dates.
- **Credentials Vault** – AES-256-GCM, separate permission, password re-entry required to reveal, every access audited.
- **Users & roles** – Super Admin, Admin, DevOps, Developer, Viewer; activity log.

## Local development
```powershell
# backend
cd backend
python -m venv .venv ; .venv\Scripts\pip install -r requirements.txt
# create backend\.env (see "Environment variables" below)
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py seed_demo --password "choose-a-password"
.venv\Scripts\python manage.py runserver 8000
.venv\Scripts\python manage.py test

# frontend (new terminal)
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api to :8000
```
If port 8000 is taken, run the backend elsewhere and put `VITE_API_PROXY=http://127.0.0.1:<port>` in `frontend/.env.local`.

With `CELERY_TASK_ALWAYS_EAGER=True` (default in dev) no Redis is needed, but scheduled monitoring only runs with a real worker:
`celery -A config worker --beat -l info`.

## Environment variables
`backend/.env` is git-ignored because it holds secrets, so create it on every new machine:

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Django signing key (long random string) |
| `DJANGO_DEBUG` | `True` for development, `False` in production |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames |
| `USE_POSTGRES`, `POSTGRES_DB/USER/PASSWORD/HOST/PORT` | Database (SQLite when `USE_POSTGRES=False`) |
| `VAULT_ENCRYPTION_KEY` | Encrypts stored passwords/keys. Generate: `python -c "import os,base64;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"`. **Back it up.** |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_TASK_ALWAYS_EAGER` | Background monitoring |
| `CORS_ALLOWED_ORIGINS` | Allowed frontend origins |
| `CSRF_TRUSTED_ORIGINS` | Production HTTPS origin(s), e.g. `https://endpoint.example.com` |

## Deploying your local data
`deploy.sh` (repo root, next to this README) also seeds a **new, empty** server. It never overwrites data that already exists, so it is safe to re-run on every update.

The data file lives **outside the repository**, in a sibling folder, so it is never committed and needs no `.gitignore` entry:

| Machine | Default location |
|---|---|
| Your PC | `..\endpoint-manager-data\initial_data.json` (next to the project folder) |
| Server | `/opt/endpoint-manager-data/initial_data.json` (next to `/opt/endpoint-manager`) |

Override either with `DEPLOY_DATA_FILE` in `.env`.

1. **On your PC**, export users, servers, websites, history and vault entries:
   `cd backend` then `.venv\Scripts\python manage.py export_local_data`
2. **Copy it to the server:** `ssh user@server mkdir -p /opt/endpoint-manager-data` then
   `scp ../endpoint-manager-data/initial_data.json user@server:/opt/endpoint-manager-data/`
3. **Use the same `VAULT_ENCRYPTION_KEY` in the server `.env` as on your PC**, otherwise stored passwords/keys cannot be decrypted. Optionally set `INITIAL_ADMIN_USERNAME` / `INITIAL_ADMIN_PASSWORD` (used only when there are no users and no data file).
4. Run `bash deploy.sh`: migrations, load the data file (empty database only), create the first admin (only if no users exist), build the frontend, restart services.

The file contains user password hashes and encrypted secrets, so keep it private.

## Down alerts
When automatic monitoring sees a website go from working to **not working** (after one quick retry to avoid false alarms) it alerts, once, and again when it recovers:
- **In the app:** a bell in the sidebar with an unread count (refreshes every 15 s; optional desktop pop-ups). Admins get every alert; other users only for websites on servers they were given.
- **E-mail:** set `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` (and `PUBLIC_URL`) in `.env`. Users need an e-mail address on their account.
- **Slack / Teams:** set `ALERT_WEBHOOK_URL` to an incoming-webhook URL.
- Sites marked *Under maintenance* never alert.

The Activity Log and password resets are **Super Admin only**.

## Who can see and add what
- **Admins** (Super Admin, Admin) see and manage everything.
- **Everyone else** sees only the servers an admin ticks for them (Users -> edit), and only the websites running on those servers. A developer given just the dev server never sees production.
- **Adding is off by default.** An admin can tick "add / edit / delete websites" and/or "add new servers" per user. Websites can only be added to the user's own servers; a server they add is theirs to manage, other servers stay read-only.
- Monitoring settings and Excel import are admin-only. Reports, dashboard, checklist, history and credentials are limited to what the user can see.

## Production
See `deploy/` (nginx site, systemd units, `deploy.sh`). Required: `DJANGO_DEBUG=False`, a strong `DJANGO_SECRET_KEY`, `USE_POSTGRES=True`, `VAULT_ENCRYPTION_KEY` (**back it up** – lost key = unreadable vault), HTTPS.

## Roles
| Role | Websites | Update status | Vault | Users |
|---|---|---|---|---|
| Super Admin | manage | yes | yes | manage |
| Admin / DevOps | manage | yes | if granted | – |
| Developer | read | yes | if granted | – |
| Viewer | read | – | never | – |
