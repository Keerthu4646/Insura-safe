param name string
param location string
param privateNetworking bool
param logAnalyticsId string
param tags object

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: take('kv-${replace(name, '-', '')}${uniqueString(resourceGroup().id)}', 24)
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enablePurgeProtection: true
    softDeleteRetentionInDays: 90
    publicNetworkAccess: privateNetworking ? 'Disabled' : 'Enabled'
    networkAcls: { defaultAction: privateNetworking ? 'Deny' : 'Allow', bypass: 'AzureServices' }
  }
}

resource jwt 'Microsoft.KeyVault/vaults/keys@2023-07-01' = {
  parent: kv
  name: 'jwt-signing'
  properties: {
    kty: 'RSA'
    keySize: 3072
    keyOps: ['sign', 'verify']
    rotationPolicy: {
      attributes: { expiryTime: 'P180D' }
      lifetimeActions: [{ action: { type: 'rotate' }, trigger: { timeBeforeExpiry: 'P30D' } }]
    }
  }
}

resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'kv-to-law'
  scope: kv
  properties: { workspaceId: logAnalyticsId, logs: [{ category: 'AuditEvent', enabled: true }] }
}

// Secrets (database URLs, redis-url, field-encryption-key, payment-webhook-secret, acs-smtp-*) are written by
// infrastructure/scripts/deploy.sh (az keyvault secret set) so that no secret value ever appears in a template.
output name string = kv.name
output uri string = kv.properties.vaultUri
