#!/usr/bin/env bash
# Runs every service's unit tests in isolation (each service has its own `app` package).
set -euo pipefail
cd "$(dirname "$0")/.."
fail=0
( cd libs/insurasafe-common && python -m pytest -q ) || fail=1
for d in services/*/; do
  if [ -d "$d/tests" ]; then
    echo "== $(basename "$d")"
    ( cd "$d" && python -m pytest -q -p no:cacheprovider ) || fail=1
  fi
done
exit $fail
