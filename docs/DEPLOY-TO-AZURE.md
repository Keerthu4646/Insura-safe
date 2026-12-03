# Deploy InsuraSafe to Azure (AKS)

Target: **AKS · PostgreSQL Flexible Server · Blob Storage · Azure AI Foundry (OpenAI + Content Safety) · Key Vault ·
API Management · Azure Monitor / App Insights / Managed Prometheus & Grafana · Service Bus (or Event Hubs/Kafka)**.

```
Internet ─► APIM (validate-jwt, rate limit, CORS) ─► AKS ingress (web app routing / NGINX)
                                                      ├─ frontend (nginx-unprivileged :8080)
                                                      └─ api-gateway ─► 14 services ─► PostgreSQL (14 DBs, private)
                                                                         │            ├─ Redis (private endpoint)
                                                                         │            ├─ Blob (7 containers, versioned, WORM audit)
                                                                         │            └─ AI Foundry (chat + embeddings) / Content Safety
                                                                         └─ Service Bus topics (1 per domain, 1 subscription per consumer)
Secrets: Key Vault ─(CSI driver)─► pods        Identity: 1 managed identity per service (Workload Identity)
Telemetry: /metrics ─► Managed Prometheus ─► Grafana dashboards · OpenTelemetry ─► App Insights · alerts ─► action group
```

## 0. Prerequisites
* Azure subscription with Owner (first run) — later runs need Contributor + User Access Administrator.
* Tools: `az` ≥ 2.60, `terraform` ≥ 1.7 (or `az bicep`), `kubectl`, `kubelogin`, `helm` ≥ 3.14, `jq`, `envsubst`, Docker.
* Quota for Azure OpenAI models in `openai_location` (default `swedencentral`): `gpt-4o-mini` and `text-embedding-3-small`.

## 1. Terraform state (once per subscription)
```bash
az group create -n rg-insurasafe-tfstate -l centralindia
az storage account create -n stinsurasafetfstate -g rg-insurasafe-tfstate --sku Standard_ZRS --min-tls-version TLS1_2 --allow-blob-public-access false
az storage container create -n tfstate --account-name stinsurasafetfstate --auth-mode login
```

## 2. Provision infrastructure
```bash
export TF_VAR_subscription_id=<subscription-guid>
infrastructure/scripts/deploy.sh dev $(git rev-parse --short HEAD) infra
```
Or with Bicep (alternative — choose one per subscription):
```bash
export PG_ADMIN_PASSWORD='<strong password>'
az deployment sub create -l centralindia -f infrastructure/bicep/main.bicep -p infrastructure/bicep/parameters/dev.bicepparam
```
Creates: VNet + NSGs, AKS (Workload Identity, OIDC issuer, Key Vault CSI, Cilium network policy, managed Prometheus),
ACR, PostgreSQL 16 with 14 databases and `VECTOR` allow-listed, Redis, Service Bus (14 topics, 1 subscription per
consumer service), Storage (8 containers, versioning, change feed, soft delete, WORM on `audit-files`), Key Vault
(+ secrets, JWT signing key), Log Analytics, App Insights, Monitor workspace, Managed Grafana, AI Foundry deployments
`chat` and `embeddings`, Content Safety, APIM (+ policies), one managed identity per service with federated credentials
and least-privilege role assignments.

## 3. Build and push images
```bash
ACR=$(terraform -chdir=terraform output -raw acr_login_server)
infrastructure/scripts/build-push.sh "$ACR" $(git rev-parse --short HEAD)
```

## 4. Deploy the apps
```bash
infrastructure/scripts/deploy.sh dev $(git rev-parse --short HEAD) apps
```
Per service: `helm upgrade --install <svc> kubernetes/helm/insurasafe-service -f values/<env>.yaml -f values/<svc>.yaml --atomic`.
The chart runs **Alembic migrations as a pre-upgrade Job**, mounts Key Vault secrets via `SecretProviderClass`, and
creates HPA, PDB, NetworkPolicy and ServiceMonitor. The script then imports `docs/api/openapi/public-api.yaml` into
APIM and applies alerts + Grafana dashboards.

Windows: `./infrastructure/scripts/deploy.ps1 -Env dev -Tag <sha> -What all`.

## 5. Sign-in with Microsoft Entra ID (MSAL)
1. App registration **InsuraSafe SPA** (redirect `https://app.<domain>`), app roles `InsuraSafe.Admin`,
   `InsuraSafe.Underwriter`, `InsuraSafe.ClaimsAdjuster`, `InsuraSafe.ClaimsManager`, `InsuraSafe.Actuary`,
   `InsuraSafe.PricingAnalyst`, `InsuraSafe.Finance`, `InsuraSafe.Analyst`, `InsuraSafe.Auditor`, `InsuraSafe.Support`.
2. identity-service env: `ENTRA_ENABLED=true`, `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`.
3. Frontend build args: `VITE_AUTH_MODE=msal`, `VITE_ENTRA_CLIENT_ID`, `VITE_ENTRA_AUTHORITY=https://login.microsoftonline.com/<tenant>`.

## 6. Verify
```bash
python tests/e2e/smoke_test.py --base https://<apim-gateway>      # dev only (creates data)
k6 run -e BASE_URL=https://<apim-gateway> tests/perf/smoke.js      # p95 < 300 ms
```
Grafana → folder *InsuraSafe*: Platform overview (RED), Event bus, Business flow, AI assistant & RAG.

## 7. Production hardening switches (`terraform/envs/prod.tfvars`)
`private_networking = true` (private endpoints for KV, Blob, ACR, OpenAI, Content Safety, Service Bus Premium),
`aks_authorized_ip_ranges`, `postgres_ha = true`, geo-redundant backups, host encryption, Premium APIM (VNet),
WORM retention locked at 2555 days. Checkov: `checkov -d terraform --config-file terraform/.checkov.yaml` (0 failed;
every skip is justified in that file).
