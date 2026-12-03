<#
.SYNOPSIS
  InsuraSafe — deploy to Azure (AKS) from Windows PowerShell 7+.
.EXAMPLE
  ./infrastructure/scripts/deploy.ps1 -Env dev -Tag 1a2b3c4 -What all
.NOTES
  Requires: az, terraform, kubectl, kubelogin, helm. Mirrors deploy.sh.
#>
param(
  [Parameter(Mandatory)][ValidateSet('dev','test','prod')][string]$Env,
  [Parameter(Mandatory)][string]$Tag,
  [ValidateSet('infra','apps','all')][string]$What = 'all',
  [switch]$AutoApprove
)
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$Tf = Join-Path $Root 'terraform'
$Helm = Join-Path $Root 'kubernetes\helm'
$Ns = 'insurasafe'
$Services = @('api-gateway','identity-service','customer-service','quote-service','premium-service','policy-service',
  'claims-service','payment-service','document-service','notification-service','rag-service','ai-assistant-service',
  'analytics-service','audit-service','admin-service')

function Step($m) { Write-Host "`n== $m" -ForegroundColor Cyan }
foreach ($t in 'az','terraform','kubectl','helm') { if (-not (Get-Command $t -ErrorAction SilentlyContinue)) { throw "missing tool: $t" } }

function Expand-Placeholders([string]$Path, [hashtable]$Vars) {
  $text = Get-Content $Path -Raw
  foreach ($k in $Vars.Keys) { $text = $text.Replace('${' + $k + '}', [string]$Vars[$k]) }
  $out = Join-Path ([IO.Path]::GetTempPath()) ("insurasafe-" + [IO.Path]::GetFileName($Path))
  Set-Content -Path $out -Value $text -Encoding utf8
  return $out
}

function Invoke-Infra {
  Step "Terraform ($Env)"
  terraform -chdir="$Tf" init -input=false "-backend-config=envs/backend.$Env.hcl"; if ($LASTEXITCODE) { throw 'init failed' }
  terraform -chdir="$Tf" plan -input=false "-var-file=envs/$Env.tfvars" "-out=$Env.tfplan"; if ($LASTEXITCODE) { throw 'plan failed' }
  if (-not $AutoApprove) { if ((Read-Host "Apply this plan to $Env? [y/N]") -ne 'y') { throw 'aborted' } }
  terraform -chdir="$Tf" apply -input=false "$Env.tfplan"; if ($LASTEXITCODE) { throw 'apply failed' }
}

function Invoke-Apps {
  Step 'Reading Terraform outputs'
  $o = terraform -chdir="$Tf" output -json | ConvertFrom-Json
  $vars = @{ AZURE_TENANT_ID = $o.tenant_id.value; IMAGE_TAG = $Tag; PUBLIC_API_BASE_URL = $o.apim_gateway_url.value }
  foreach ($s in $Services) { $vars[($s.ToUpper().Replace('-','_') + '_CLIENT_ID')] = $o.workload_identity_client_ids.value.$s }

  Step 'AKS credentials'
  az aks get-credentials -g $o.resource_group.value -n $o.aks_name.value --overwrite-existing
  if (Get-Command kubelogin -ErrorAction SilentlyContinue) { kubelogin convert-kubeconfig -l azurecli }
  kubectl apply -f (Join-Path $Root 'kubernetes\manifests\00-namespace.yaml')

  Step "Helm releases ($Env, tag $Tag)"
  $envValues = Expand-Placeholders (Join-Path $Helm "values\$Env.yaml") $vars
  $ordered = @('identity-service') + ($Services | Where-Object { $_ -ne 'identity-service' })
  foreach ($s in $ordered) {
    $svcValues = Expand-Placeholders (Join-Path $Helm "values\$s.yaml") $vars
    $hargs = @('upgrade','--install',$s,(Join-Path $Helm 'insurasafe-service'),'--namespace',$Ns,'--atomic','--wait','--timeout','10m',
      '-f',$envValues,'-f',$svcValues,'--set',"keyVault.name=$($o.key_vault_name.value)",'--set',"image.tag=$Tag",
      '--set',"image.repository=$($o.acr_login_server.value)/insurasafe/$s",
      '--set-string',"env.STORAGE_ACCOUNT_URL=$($o.storage_account_url.value.TrimEnd('/'))",
      '--set-string',"env.AI_FOUNDRY_ENDPOINT=$($o.ai_foundry_endpoint.value.TrimEnd('/'))",
      '--set-string',"env.AI_CONTENT_SAFETY_ENDPOINT=$($o.content_safety_endpoint.value.TrimEnd('/'))")
    if ($o.servicebus_fqdn.value) { $hargs += @('--set-string',"env.SERVICEBUS_FQDN=$($o.servicebus_fqdn.value)") }
    if ($o.kafka_bootstrap.value) { $hargs += @('--set-string',"env.KAFKA_BOOTSTRAP=$($o.kafka_bootstrap.value)",'--set-string','env.EVENT_BUS_DRIVER=kafka') }
    helm @args; if ($LASTEXITCODE) { throw "helm failed for $s" }
  }
  helm upgrade --install frontend (Join-Path $Helm 'insurasafe-frontend') --namespace $Ns --atomic --wait --timeout 10m `
    --set "image.repository=$($o.acr_login_server.value)/insurasafe/frontend" --set "image.tag=$Tag"

  Step 'APIM: import public OpenAPI'
  python (Join-Path $Root 'tools\merge_openapi.py')
  $apim = az apim list -g $o.resource_group.value --query '[0].name' -o tsv
  az apim api import -g $o.resource_group.value -n $apim --api-id insurasafe-v1 --path '' --specification-format OpenApi `
    --specification-path (Join-Path $Root 'docs\api\openapi\public-api.yaml') | Out-Null

  Step 'Observability'
  kubectl apply -f (Join-Path $Root 'kubernetes\observability\alerts.yaml')
  kubectl apply -f (Join-Path $Root 'kubernetes\observability\grafana-dashboards.configmaps.yaml')
  kubectl -n $Ns get deploy -o wide
}

switch ($What) { 'infra' { Invoke-Infra } 'apps' { Invoke-Apps } 'all' { Invoke-Infra; Invoke-Apps } }
