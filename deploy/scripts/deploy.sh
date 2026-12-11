#!/usr/bin/env bash
# Run on the server from the project root (e.g. /opt/endpoint-manager) after pulling new code.
# Safe to re-run: data/admin seeding only happens on an empty database.
set -euo pipefail
cd "$(dirname "$0")/../.."

echo "==> Backend: dependencies, migrations, static files"
(
  cd backend
  .venv/bin/pip install -r requirements.txt
  .venv/bin/python manage.py migrate --noinput
  .venv/bin/python manage.py collectstatic --noinput

  echo "==> Seed: load local data from the file outside the repo, if it exists (empty DB only)"
  .venv/bin/python manage.py import_initial_data

  echo "==> Seed: first Super Admin from INITIAL_ADMIN_* in .env (only if no users exist)"
  .venv/bin/python manage.py create_admin
)

echo "==> Frontend: build"
(cd frontend && npm ci && npm run build)

echo "==> Restart services"
sudo systemctl restart endpoint-manager endpoint-manager-worker
sudo nginx -t && sudo systemctl reload nginx
echo "Done."
