#!/usr/bin/env bash
# InsuraSafe — deploy the platform to AKS from Terraform outputs.
#
#   infrastructure/scripts/deploy.sh <env> <image-tag> [infra|apps|all]
#
# infra : terraform init/plan/apply for terraform/envs/<env>.tfvars
# apps  : render Helm values from Terraform outputs and `helm upgrade --install` every service + frontend,
#         import the public OpenAPI into APIM, apply observability (alerts + Grafana dashboards)
# all   : both (default)
#
# Prerequisites: az (logged in, or OIDC in CI), terraform >= 1.7, kubectl, kubelogin, helm >= 3.14, envsubst, jq.
# Secrets never pass through this script's arguments: they live in Key Vault and reach pods via the CSI driver.
set -euo pipefail

ENV="${1:?usage: deploy.sh <dev|test|prod> <image-tag> [infra|apps|all]}"
TAG="${2:?image tag required (e.g. git sha)}"
WHAT="${3:-all}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
NS=insurasafe
TF="$ROOT/terraform"
HELM="$ROOT/kubernetes/helm"
SERVICES=(api-gateway identity-service customer-service quote-service premium-service policy-service claims-service
          payment-service document-service notification-service rag-service ai-assistant-service analytics-service
          audit-service admin-service)

log() { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }
need() { command -v "$1" >/dev/null || { echo "missing tool: $1" >&2; exit 1; }; }
for t in az terraform kubectl helm jq envsubst; do need "$t"; done

infra() {
  log "Terraform ($ENV)"
  terraform -chdir="$TF" init -input=false -backend-config="envs/backend.$ENV.hcl"
  terraform -chdir="$TF" plan -input=false -var-file="envs/$ENV.tfvars" -out="$ENV.tfplan"
  if [[ "${AUTO_APPROVE:-false}" != "true" ]]; then
    read -r -p "Apply this plan to $ENV? [y/N] " ok; [[ "$ok" == "y" ]] || { echo "aborted"; exit 1; }
  fi
  terraform -chdir="$TF" apply -input=false "$ENV.tfplan"
}

apps() {
  log "Reading Terraform outputs"
  OUT="$(terraform -chdir="$TF" output -json)"
  o() { jq -r ".$1.value" <<<"$OUT"; }
  RG="$(o resource_group)"; AKS="$(o aks_name)"; ACR="$(o acr_login_server)"; KV="$(o key_vault_name)"
  export AZURE_TENANT_ID="$(o tenant_id)" IMAGE_TAG="$TAG"
  export PUBLIC_API_BASE_URL="$(o apim_gateway_url)"
  SB="$(o servicebus_fqdn)"; ST="$(o storage_account_url)"; AIF="$(o ai_foundry_endpoint)"; CS="$(o content_safety_endpoint)"
  KAFKA="$(o kafka_bootstrap)"
  for s in "${SERVICES[@]}"; do
    var="$(tr 'a-z-' 'A-Z_' <<<"$s")_CLIENT_ID"
    export "$var=$(jq -r ".workload_identity_client_ids.value[\"$s\"]" <<<"$OUT")"
  done

  log "AKS credentials"
  az aks get-credentials -g "$RG" -n "$AKS" --overwrite-existing
  command -v kubelogin >/dev/null && kubelogin convert-kubeconfig -l azurecli

  log "Namespace, policies and quotas"
  kubectl apply -f "$ROOT/kubernetes/manifests/00-namespace.yaml"

  log "Helm releases ($ENV, tag $TAG)"
  WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
  envsubst < "$HELM/values/$ENV.yaml" > "$WORK/env.yaml"
  common=(--namespace "$NS" --atomic --wait --timeout 10m --history-max 10 -f "$WORK/env.yaml"
          --set "keyVault.name=$KV" --set "image.tag=$TAG")
  # identity first (JWKS), then everything else in parallel-safe order
  for s in identity-service "${SERVICES[@]}"; do
    [[ -f "$WORK/$s.done" ]] && continue
    envsubst < "$HELM/values/$s.yaml" > "$WORK/$s.yaml"
    extra=(--set "image.repository=$ACR/insurasafe/$s" --set-string "env.STORAGE_ACCOUNT_URL=${ST%/}"
           --set-string "env.AI_FOUNDRY_ENDPOINT=${AIF%/}" --set-string "env.AI_CONTENT_SAFETY_ENDPOINT=${CS%/}")
    if [[ -n "$SB" ]]; then extra+=(--set-string "env.SERVICEBUS_FQDN=$SB" --set-string "env.EVENT_BUS_DRIVER=servicebus"); fi
    if [[ -n "$KAFKA" ]]; then extra+=(--set-string "env.KAFKA_BOOTSTRAP=$KAFKA" --set-string "env.EVENT_BUS_DRIVER=kafka"); fi
    helm upgrade --install "$s" "$HELM/insurasafe-service" "${common[@]}" -f "$WORK/$s.yaml" "${extra[@]}"
    touch "$WORK/$s.done"
  done
  helm upgrade --install frontend "$HELM/insurasafe-frontend" --namespace "$NS" --atomic --wait --timeout 10m \
    --set "image.repository=$ACR/insurasafe/frontend" --set "image.tag=$TAG"

  log "APIM: import public OpenAPI"
  APIM="$(az apim list -g "$RG" --query '[0].name' -o tsv)"
  python3 "$ROOT/tools/merge_openapi.py"
  az apim api import -g "$RG" -n "$APIM" --api-id insurasafe-v1 --path "" \
    --specification-format OpenApi --specification-path "$ROOT/docs/api/openapi/public-api.yaml" >/dev/null

  log "Observability"
  kubectl apply -f "$ROOT/kubernetes/observability/alerts.yaml" || echo "PrometheusRule CRD missing — using Azure Monitor alert rules from Terraform"
  kubectl apply -f "$ROOT/kubernetes/observability/grafana-dashboards.configmaps.yaml" || true

  log "Rollout status"
  kubectl -n "$NS" get deploy -o wide
  echo "done: $ENV @ $TAG"
}

case "$WHAT" in
  infra) infra ;;
  apps) apps ;;
  all) infra; apps ;;
  *) echo "unknown target $WHAT"; exit 1 ;;
esac
