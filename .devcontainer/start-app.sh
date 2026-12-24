#!/usr/bin/env bash
# Starts the app the way the tour and the exercises expect it: demo data, clock frozen at Monday 4 January 2027, 09:30.
#   bash .devcontainer/start-app.sh            start, or start again after Ctrl+C; keeps your bookings
#   bash .devcontainer/start-app.sh --fresh    start over with the original demo data
set -euo pipefail
cd "$(dirname "$0")/../room-booking"
export APP_NOW=2027-01-04T09:30 ENABLE_TEST_API=1 RUN_SCHEDULER=0
# In a codespace the browser reaches the app through GitHub's address; the app answers only to names it knows.
if [ -n "${CODESPACE_NAME:-}" ]; then
  export ALLOWED_HOSTS="127.0.0.1,localhost,[::1],${CODESPACE_NAME}-8765.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
fi
if [ "${1:-}" = "--fresh" ] || [ ! -f .state/booking.db ]; then
  ../.venv/bin/python run.py --reset --profile demo
fi
exec ../.venv/bin/python run.py
