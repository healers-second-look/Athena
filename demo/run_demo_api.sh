#!/usr/bin/env bash
# Run the Athena API for the demo: fully offline models (Ollama + whisper.cpp),
# the athena_demo database, the harness_check evidence graph, and (when built)
# the doctor workspace served from the same origin for the Android app.
set -euo pipefail
cd "$(dirname "$0")/.."

VENV_PY="${VENV_PY:-/Users/trickyoutlaw/Documents/Coding/PROJECTS/SIH/athena/Athena/.venv/bin/python}"
export PYTHONPATH=src
export ATHENA_DATABASE_URL="postgresql+psycopg://athena:athena@localhost:5433/athena_demo"
export ATHENA_API_KEY="${ATHENA_API_KEY:-demo-service-key}"
export ATHENA_COOKIE_INSECURE=1                 # demo over plain http on localhost / LAN
export ATHENA_CORS_ORIGINS="http://localhost:5180,https://localhost"   # https://localhost = the Android app launcher
export FALKORDB_HOST=localhost
export FALKORDB_GRAPH_NAME=harness_check
export ATHENA_PATIENT_PROJECTION=1
if [ "${DEMO_MODELS:-local}" = "gemini" ]; then
  # Gemini for the language models, Whisper still local. Key lives in a git-ignored file.
  set -a; . demo/.env.gemini.local; set +a
  export ATHENA_MODEL_PROFILES="config/models.gemini.example.yaml"
  export ATHENA_MODEL_ROUTES="config/routes.gemini-demo.yaml"
else
  export ATHENA_MODEL_PROFILES="config/models.local.example.yaml"
  export ATHENA_MODEL_ROUTES="config/routes.review-required.yaml"   # see config/routing.review-required.yaml
fi
export ATHENA_SESSION_IDLE_MINUTES="${ATHENA_SESSION_IDLE_MINUTES:-120}"   # long demo sessions
if [ -d web/dist ]; then export ATHENA_SERVE_WEB_DIST="$PWD/web/dist"; fi

HOST="${HOST:-127.0.0.1}"   # use HOST=0.0.0.0 to reach it from a phone on the same Wi-Fi
exec "$VENV_PY" -m uvicorn secondlook.api.app:create_app --factory --host "$HOST" --port 8000
