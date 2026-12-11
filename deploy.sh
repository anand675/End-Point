#!/usr/bin/env bash
# Endpoint Manager - post-deploy script. Works from ANY location:
#   * in the repo root (next to README.md, where BDMS puts it), or kept OUTSIDE the repo folder
#   * it finds the project itself (a folder containing backend/manage.py)
# Override detection with:  PROJECT_DIR=/path/to/End-Point bash deploy.sh
# Preview what it detected: DRY_RUN=1 bash deploy.sh
# Safe to re-run: data/admin seeding only happens on an empty database.
# To push NEW local data onto a server that already has data:  SEED_FORCE=1 bash deploy.sh
#   (re-export first on your PC: python manage.py export_local_data)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

find_root() {
  local c
  # Direct candidates: explicit override, current dir, script dir, repo folder next to the script, parents.
  for c in "${PROJECT_DIR:-}" "$PWD" "$SCRIPT_DIR" "$SCRIPT_DIR/End-Point" "$SCRIPT_DIR/.." "$SCRIPT_DIR/../.."; do
    if [ -n "$c" ] && [ -f "$c/backend/manage.py" ]; then (cd "$c" && pwd); return 0; fi
  done
  # One level down (script kept in a parent folder such as /home/ubuntu/apps/end_point_checking).
  for c in "$SCRIPT_DIR"/*/ "$PWD"/*/; do
    if [ -f "${c}backend/manage.py" ]; then (cd "$c" && pwd); return 0; fi
  done
  return 1
}

ROOT="$(find_root)" || {
  echo "ERROR: project folder not found (looked for backend/manage.py near $SCRIPT_DIR and $PWD)."
  echo "       Run again with PROJECT_DIR=/path/to/End-Point"
  exit 1
}

# Python: the platform's venv in the repo root, a local venv, else system python3.
PY=""
for p in "$ROOT/venv/bin/python" "$ROOT/.venv/bin/python" "$ROOT/backend/venv/bin/python" "$ROOT/backend/.venv/bin/python"; do
  if [ -x "$p" ]; then PY="$p"; break; fi
done
[ -n "$PY" ] || PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "ERROR: no Python found (looked for $ROOT/venv and python3)."; exit 1; }

echo "Project : $ROOT"
echo "Python  : $PY"
if [ "${DRY_RUN:-0}" = "1" ]; then echo "(dry run: nothing executed)"; exit 0; fi

cd "$ROOT/backend"

echo "==> Backend: dependencies, migrations, static files"
"$PY" -m pip install -r requirements.txt
"$PY" manage.py migrate --noinput
"$PY" manage.py collectstatic --noinput

echo "==> Seed: load local data from the file outside the repo, if it exists (empty DB only)"
if [ "${SEED_FORCE:-0}" = "1" ]; then
  echo "    SEED_FORCE=1: re-applying the data file over existing rows (same ids are overwritten)"
  "$PY" manage.py import_initial_data --force
else
  "$PY" manage.py import_initial_data
fi

echo "==> Seed: first Super Admin from INITIAL_ADMIN_* in .env (only if no users exist)"
"$PY" manage.py create_admin

if [ -f "$ROOT/frontend/package.json" ] && command -v npm >/dev/null 2>&1; then
  echo "==> Frontend: build"
  (cd "$ROOT/frontend" && { npm ci || npm install; } && npm run build)
else
  echo "==> Frontend: skipped (no frontend/package.json or npm not installed)"
fi

echo "==> Automatic monitoring service (detects down / not-working applications)"
# A small always-on loop (manage.py run_monitor). Needs no Redis/Celery.
if command -v systemctl >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
  sudo -n tee /etc/systemd/system/end-point-monitor.service >/dev/null <<UNIT
[Unit]
Description=Endpoint Manager - automatic website monitoring
After=network.target

[Service]
Type=simple
User=$(id -un)
WorkingDirectory=$ROOT/backend
EnvironmentFile=-$ROOT/.env
EnvironmentFile=-$ROOT/backend/.env
ExecStart=$PY manage.py run_monitor
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
  sudo -n systemctl daemon-reload
  sudo -n systemctl enable end-point-monitor.service >/dev/null 2>&1 || true
  sudo -n systemctl restart end-point-monitor.service \
    && echo "monitor service: $(systemctl is-active end-point-monitor.service)" \
    || echo "WARNING: could not start end-point-monitor.service"
else
  echo "WARNING: no passwordless sudo/systemd - start monitoring manually: $PY manage.py run_monitor"
fi

echo "==> Restart services (only those that exist on this server)"
for unit in endpoint-manager endpoint-manager-worker end-point-checking-test; do
  if systemctl cat "$unit" >/dev/null 2>&1; then
    sudo -n systemctl restart "$unit" && echo "restarted $unit" || echo "WARNING: could not restart $unit"
  fi
done
if sudo -n nginx -t >/dev/null 2>&1; then sudo -n systemctl reload nginx && echo "reloaded nginx"; else echo "(nginx not reloaded)"; fi
echo "Done."
