#!/usr/bin/env bash
set -euo pipefail

python3 docs/preview.py --base /nested/scout --port 19187 &
preview=$!
trap 'kill "$preview" 2>/dev/null || true; wait "$preview" || true' EXIT
curl -fsS --retry 10 --retry-connrefused --retry-delay 1 \
  http://127.0.0.1:19187/nested/scout/ -o /dev/null
kill -0 "$preview"
node tests/activity_ui.cjs
node tests/suite_ui.cjs
