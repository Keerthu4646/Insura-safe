param name string
param location string
param env string
param privateNetworking bool
param logAnalyticsId string
param tags object
param auditRetentionDays int = env == 'prod' ? 2555 : 30

var containers = ['policies', 'quotes', 'claims', 'reports', 'notifications', 'generated-documents', 'audit-files', 'rag-sources']

resource sa 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: take('st${replace(name, '-', '')}${uniqueString(resourceGroup().id)}', 24)
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: env == 'prod' ? 'Standard_GZRS' : 'Standard_ZRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    publicNetworkAccess: privateNetworking ? 'Disabled' : 'Enabled'
    encryption: {
      requireInfrastructureEncryption: true
      keySource: 'Microsoft.Storage'
      services: { blob: { enabled: true } }
    }
  }
}

resource blobSvc 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: sa
  name: 'default'
  properties: {
    isVersioningEnabled: true // every generated document is versioned
    changeFeed: { enabled: true }
    deleteRetentionPolicy: { enabled: true, days: 30 }
    containerDeleteRetentionPolicy: { enabled: true, days: 30 }
    restorePolicy: { enabled: true, days: 29 }
  }
}

resource cs 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = [for c in containers: {
  parent: blobSvc
  name: c
  properties: { publicAccess: 'None' }
}]

resource worm 'Microsoft.Storage/storageAccounts/blobServices/containers/immutabilityPolicies@2023-05-01' = {
  name: '${sa.name}/default/audit-files/default'
  properties: { immutabilityPeriodSinceCreationInDays: auditRetentionDays, allowProtectedAppendWritesAll: true }
  dependsOn: [cs]
}

resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'blob-to-law'
  scope: blobSvc
  properties: {
    workspaceId: logAnalyticsId
    logs: [{ category: 'StorageRead', enabled: true }, { category: 'StorageWrite', enabled: true }, { category: 'StorageDelete', enabled: true }]
  }
}

output name string = sa.name
output blobEndpoint string = sa.properties.primaryEndpoints.blob
