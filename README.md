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
copy .env.example .env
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

## Production
See `deploy/` (nginx site, systemd units, `deploy.sh`). Required: `DJANGO_DEBUG=False`, a strong `DJANGO_SECRET_KEY`, `USE_POSTGRES=True`, `VAULT_ENCRYPTION_KEY` (**back it up** – lost key = unreadable vault), HTTPS.

## Roles
| Role | Websites | Update status | Vault | Users |
|---|---|---|---|---|
| Super Admin | manage | yes | yes | manage |
| Admin / DevOps | manage | yes | if granted | – |
| Developer | read | yes | if granted | – |
| Viewer | read | – | never | – |
