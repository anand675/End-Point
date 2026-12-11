#!/usr/bin/env bash
# Run on the server from /opt/endpoint-manager after pulling new code.
set -euo pipefail
cd "$(dirname "$0")/../.."

(cd backend && .venv/bin/pip install -r requirements.txt \
  && .venv/bin/python manage.py migrate --noinput \
  && .venv/bin/python manage.py collectstatic --noinput)
(cd frontend && npm ci && npm run build)

sudo systemctl restart endpoint-manager endpoint-manager-worker
sudo nginx -t && sudo systemctl reload nginx
