#!/usr/bin/env bash
# Runs once, when the container is created: everything the app and both test suites need.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -x .venv/bin/python ] || python -m venv .venv          # outside room-booking/, as the hackathon verifier requires
.venv/bin/pip install --quiet -r room-booking/requirements-dev.txt
cd room-booking/e2e
npm ci --no-fund --no-audit
npx playwright install --with-deps chromium
npx bddgen
