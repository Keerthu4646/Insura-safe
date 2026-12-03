// One user-assigned identity per service, federated to its Kubernetes ServiceAccount (Workload Identity),
// plus least-privilege data-plane role assignments.
param name string
param location string
param services array
param oidcIssuerUrl string
param keyVaultName string
param storageAccountName string
param openAiName string
param contentSafetyName string
param serviceBusName string
param tags object
param namespace string = 'insurasafe'

var roles = {
  kvSecretsUser: '4633458b-17de-408a-b874-0445c86b69e6'
  kvCryptoUser: '12338af0-0e69-4776-bea7-57ae8d297424'
  blobContributor: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
  blobDelegator: 'db58b8e5-c6ad-4a2a-8342-4190687cbf4a'
  openAiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  cognitiveUser: 'a97b65f3-24c7-4388-baec-2e87135dc908'
  sbSender: '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39'
  sbReceiver: '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'
}
var blobWriters = ['policy-service', 'quote-service', 'claims-service', 'document-service', 'notification-service', 'rag-service', 'analytics-service', 'audit-service']
var aiUsers = ['ai-assistant-service', 'rag-service']

resource ids 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = [for s in services: {
  name: 'id-${name}-${s}'
  location: location
  tags: tags
}]

@batchSize(1) // federated credentials on one tenant must be created serially
resource fics 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = [for (s, i) in services: {
  parent: ids[i]
  name: 'fic-${s}'
  properties: { issuer: oidcIssuerUrl, subject: 'system:serviceaccount:${namespace}:${s}', audiences: ['api://AzureADTokenExchange'] }
}]

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = { name: keyVaultName }
resource sa 'Microsoft.Storage/storageAccounts@2023-05-01' existing = { name: storageAccountName }
resource openai 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = { name: openAiName }
resource safety 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = { name: contentSafetyName }
resource sb 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' existing = if (!empty(serviceBusName)) { name: serviceBusName }

resource kvRead 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (s, i) in services: {
  name: guid(kv.id, s, roles.kvSecretsUser)
  scope: kv
  properties: { principalId: ids[i].properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.kvSecretsUser) }
}]

resource kvCrypto 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(kv.id, 'identity-service', roles.kvCryptoUser)
  scope: kv
  properties: { principalId: ids[indexOf(services, 'identity-service')].properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.kvCryptoUser) }
}

resource blob 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for s in blobWriters: {
  name: guid(sa.id, s, roles.blobContributor)
  scope: sa
  properties: { principalId: ids[indexOf(services, s)].properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.blobContributor) }
}]

resource blobSas 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for s in blobWriters: {
  name: guid(sa.id, s, roles.blobDelegator)
  scope: sa
  properties: { principalId: ids[indexOf(services, s)].properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.blobDelegator) }
}]

resource ai 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for s in aiUsers: {
  name: guid(openai.id, s, roles.openAiUser)
  scope: openai
  properties: { principalId: ids[indexOf(services, s)].properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.openAiUser) }
}]

resource cs 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(safety.id, 'ai-assistant-service', roles.cognitiveUser)
  scope: safety
  properties: { principalId: ids[indexOf(services, 'ai-assistant-service')].properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveUser) }
}

resource sbSend 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (s, i) in services: if (!empty(serviceBusName) && s != 'api-gateway') {
  name: guid(serviceBusName, s, roles.sbSender)
  scope: sb
  properties: { principalId: ids[i].properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.sbSender) }
}]

resource sbRecv 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (s, i) in services: if (!empty(serviceBusName) && s != 'api-gateway') {
  name: guid(serviceBusName, s, roles.sbReceiver)
  scope: sb
  properties: { principalId: ids[i].properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.sbReceiver) }
}]

output clientIds array = [for (s, i) in services: { service: s, clientId: ids[i].properties.clientId }]
