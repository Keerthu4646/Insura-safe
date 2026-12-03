// InsuraSafe — Azure landing zone in Bicep (alternative to terraform/; keep one as the source of truth per subscription).
// az deployment sub create -l centralindia -f main.bicep -p parameters/dev.bicepparam
targetScope = 'subscription'

@allowed(['dev', 'test', 'prod'])
param env string
param location string = 'centralindia'
param openAiLocation string = 'swedencentral'
param prefix string = 'insurasafe'
@description('Entra group object ids that receive AKS cluster-admin via Azure RBAC')
param aksAdminGroupObjectIds array = []
param aksAuthorizedIpRanges array = []
@allowed(['servicebus', 'kafka'])
param eventDriver string = 'servicebus'
param privateNetworking bool = false
param publicApiHost string
param apimPublisherEmail string = 'platform@insurasafe.example'
@secure()
param postgresAdminPassword string
param tags object = {}

var name = '${prefix}-${env}'
var allTags = union({ app: 'insura-safe', env: env, managed_by: 'bicep' }, tags)
var services = [
  'api-gateway', 'identity-service', 'customer-service', 'quote-service', 'premium-service', 'policy-service', 'claims-service'
  'payment-service', 'document-service', 'notification-service', 'rag-service', 'ai-assistant-service', 'analytics-service'
  'audit-service', 'admin-service'
]
var databases = ['identity_db', 'customer_db', 'quote_db', 'premium_db', 'policy_db', 'claims_db', 'payment_db', 'document_db'
  'notification_db', 'rag_db', 'assistant_db', 'analytics_db', 'audit_db', 'admin_db']
var topics = ['identity', 'customer', 'quote', 'premium', 'policy', 'claims', 'payment', 'document', 'notification', 'rag', 'ai'
  'analytics', 'audit', 'admin']
var subscriptions = {
  'customer-service': ['identity']
  'identity-service': ['admin']
  'quote-service': ['premium']
  'policy-service': ['customer', 'identity', 'payment', 'quote']
  'claims-service': ['document', 'payment', 'policy']
  'payment-service': ['claims', 'policy']
  'document-service': ['claims', 'payment', 'policy', 'quote', 'rag']
  'notification-service': ['analytics', 'claims', 'customer', 'identity', 'payment', 'policy', 'quote']
  'rag-service': ['document']
  'analytics-service': ['ai', 'claims', 'payment', 'policy', 'quote']
  'audit-service': topics
  'admin-service': ['ai', 'claims', 'policy', 'premium']
}

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: 'rg-${name}'
  location: location
  tags: allTags
}

module network 'modules/network.bicep' = {
  scope: rg
  name: 'network'
  params: { name: name, location: location, tags: allTags }
}

module monitoring 'modules/monitoring.bicep' = {
  scope: rg
  name: 'monitoring'
  params: { name: name, location: location, env: env, tags: allTags }
}

module registry 'modules/acr.bicep' = {
  scope: rg
  name: 'acr'
  params: { name: name, location: location, env: env, privateNetworking: privateNetworking, tags: allTags }
}

module aks 'modules/aks.bicep' = {
  scope: rg
  name: 'aks'
  params: {
    name: name
    location: location
    env: env
    subnetId: network.outputs.aksSubnetId
    logAnalyticsId: monitoring.outputs.logAnalyticsId
    adminGroupObjectIds: aksAdminGroupObjectIds
    authorizedIpRanges: aksAuthorizedIpRanges
    acrId: registry.outputs.acrId
    tags: allTags
  }
}

module data 'modules/data.bicep' = {
  scope: rg
  name: 'data'
  params: {
    name: name
    location: location
    env: env
    postgresSubnetId: network.outputs.postgresSubnetId
    vnetId: network.outputs.vnetId
    peSubnetId: network.outputs.peSubnetId
    adminPassword: postgresAdminPassword
    databases: databases
    tags: allTags
  }
}

module messaging 'modules/messaging.bicep' = {
  scope: rg
  name: 'messaging'
  params: { name: name, location: location, env: env, driver: eventDriver, topics: topics, subscriptions: subscriptions, tags: allTags }
}

module storage 'modules/storage.bicep' = {
  scope: rg
  name: 'storage'
  params: { name: name, location: location, env: env, privateNetworking: privateNetworking, logAnalyticsId: monitoring.outputs.logAnalyticsId, tags: allTags }
}

module keyvault 'modules/keyvault.bicep' = {
  scope: rg
  name: 'keyvault'
  params: { name: name, location: location, privateNetworking: privateNetworking, logAnalyticsId: monitoring.outputs.logAnalyticsId, tags: allTags }
}

module ai 'modules/ai.bicep' = {
  scope: rg
  name: 'ai'
  params: { name: name, location: location, openAiLocation: openAiLocation, env: env, privateNetworking: privateNetworking, tags: allTags }
}

module identities 'modules/identities.bicep' = {
  scope: rg
  name: 'identities'
  params: {
    name: name
    location: location
    services: services
    oidcIssuerUrl: aks.outputs.oidcIssuerUrl
    keyVaultName: keyvault.outputs.name
    storageAccountName: storage.outputs.name
    openAiName: ai.outputs.openAiName
    contentSafetyName: ai.outputs.contentSafetyName
    serviceBusName: messaging.outputs.serviceBusName
    tags: allTags
  }
}

module apim 'modules/apim.bicep' = {
  scope: rg
  name: 'apim'
  params: {
    name: name
    location: location
    env: env
    publisherEmail: apimPublisherEmail
    publicApiHost: publicApiHost
    appInsightsId: monitoring.outputs.appInsightsId
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    tags: allTags
  }
}

output resourceGroup string = rg.name
output aksName string = aks.outputs.name
output acrLoginServer string = registry.outputs.loginServer
output keyVaultName string = keyvault.outputs.name
output storageAccountUrl string = storage.outputs.blobEndpoint
output serviceBusFqdn string = messaging.outputs.fqdn
output postgresFqdn string = data.outputs.postgresFqdn
output aiFoundryEndpoint string = ai.outputs.openAiEndpoint
output contentSafetyEndpoint string = ai.outputs.contentSafetyEndpoint
output apimGatewayUrl string = apim.outputs.gatewayUrl
output workloadIdentityClientIds array = identities.outputs.clientIds
output apimName string = apim.outputs.name
