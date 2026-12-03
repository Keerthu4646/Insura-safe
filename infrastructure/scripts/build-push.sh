#!/usr/bin/env bash
# Build and push every image to ACR:  infrastructure/scripts/build-push.sh <acr-login-server> <tag>
set -euo pipefail
ACR="${1:?acr login server}"; TAG="${2:?tag}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$ROOT"
az acr login -n "${ACR%%.*}"
for d in services/*/; do
  s="$(basename "$d")"
  docker build -f "$d/Dockerfile" -t "$ACR/insurasafe/$s:$TAG" .
  docker push "$ACR/insurasafe/$s:$TAG"
done
docker build -f frontend/Dockerfile -t "$ACR/insurasafe/frontend:$TAG" \
  --build-arg VITE_AUTH_MODE="${VITE_AUTH_MODE:-local}" --build-arg VITE_ENTRA_CLIENT_ID="${VITE_ENTRA_CLIENT_ID:-}" \
  --build-arg VITE_ENTRA_AUTHORITY="${VITE_ENTRA_AUTHORITY:-}" frontend
docker push "$ACR/insurasafe/frontend:$TAG"
