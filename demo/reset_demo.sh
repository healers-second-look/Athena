#!/usr/bin/env bash
# Reset the demo to a clean state:
#   - fresh Postgres database "athena_demo" (migrated to head)
#   - a demo doctor account (password generated once, kept in demo/.env.demo.local,
#     which git ignores)
#   - two background patients so "My patients" isn't empty
# The main demo patient is created live during the demo.
#
# Requires: the Postgres test container (athena-test-pg on :5433), FalkorDB with the
# harness_check graph, and the Athena API running against athena_demo — start it
# with demo/run_demo_api.sh after this script.
set -euo pipefail
cd "$(dirname "$0")/.."

VENV_PY="${VENV_PY:-/Users/trickyoutlaw/Documents/Coding/PROJECTS/SIH/athena/Athena/.venv/bin/python}"
DB_URL="postgresql+psycopg://athena:athena@localhost:5433/athena_demo"
ENV_FILE="demo/.env.demo.local"
EMAIL="demo.doctor@athena.local"

docker exec athena-test-pg psql -U athena -q -c "DROP DATABASE IF EXISTS athena_demo" \
  -c "CREATE DATABASE athena_demo"
ATHENA_DATABASE_URL="$DB_URL" PYTHONPATH=src "$VENV_PY" -m alembic upgrade head >/dev/null
echo "database athena_demo migrated"

# Curated access pathways (India, US) into the demo graph. Every entry is marked
# unreviewed and the UI says so.
FALKORDB_GRAPH_NAME=harness_check PYTHONPATH=src "$VENV_PY" -m secondlook.tier1.access_pathway_loader >/dev/null
echo "access pathways loaded into harness_check"

if [ ! -f "$ENV_FILE" ]; then
  PW="Demo-$("$VENV_PY" -c 'import secrets; print(secrets.token_urlsafe(9))')"
  printf 'ATHENA_DEMO_EMAIL=%s\nATHENA_DEMO_PASSWORD=%s\n' "$EMAIL" "$PW" > "$ENV_FILE"
  chmod 600 "$ENV_FILE"
fi
PW="$(grep ATHENA_DEMO_PASSWORD "$ENV_FILE" | cut -d= -f2-)"
echo "$PW" | ATHENA_DATABASE_URL="$DB_URL" PYTHONPATH=src "$VENV_PY" validation/staff_admin.py \
  create --email "$EMAIL" --name "Dr Demo (synthetic)" --role doctor --password-stdin >/dev/null
echo "demo doctor $EMAIL created (password in $ENV_FILE)"

if curl -s http://localhost:8000/api/auth/me >/dev/null 2>&1; then
  ATHENA_API_KEY="${ATHENA_API_KEY:-demo-service-key}" ATHENA_DATABASE_URL="$DB_URL" \
    "$VENV_PY" demo/seed_background.py --base-url http://localhost:8000 --doctor-email "$EMAIL"
else
  echo "API not running yet. Start demo/run_demo_api.sh, then seed the two background patients with:"
  echo "  ATHENA_API_KEY=demo-service-key ATHENA_DATABASE_URL=$DB_URL $VENV_PY demo/seed_background.py --base-url http://localhost:8000 --doctor-email $EMAIL"
fi
