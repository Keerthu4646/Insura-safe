param name string
param location string
param env string
param publisherEmail string
param publicApiHost string
param appInsightsId string
@secure()
param appInsightsConnectionString string
param tags object

resource apim 'Microsoft.ApiManagement/service@2023-09-01-preview' = {
  name: 'apim-${name}-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: { name: env == 'prod' ? 'Premium' : 'Developer', capacity: 1 }
  identity: { type: 'SystemAssigned' }
  properties: {
    publisherName: 'InsuraSafe'
    publisherEmail: publisherEmail
    apiVersionConstraint: { minApiVersion: '2021-08-01' }
    customProperties: {
      'Microsoft.WindowsAzure.ApiManagement.Gateway.Security.Protocols.Tls10': 'false'
      'Microsoft.WindowsAzure.ApiManagement.Gateway.Security.Protocols.Tls11': 'false'
      'Microsoft.WindowsAzure.ApiManagement.Gateway.Security.Ciphers.TLS_RSA_WITH_AES_128_CBC_SHA': 'false'
      'Microsoft.WindowsAzure.ApiManagement.Gateway.Security.Ciphers.TLS_RSA_WITH_AES_256_CBC_SHA': 'false'
    }
  }
}

resource oidc 'Microsoft.ApiManagement/service/namedValues@2023-09-01-preview' = {
  parent: apim
  name: 'insurasafe-oidc-url'
  properties: { displayName: 'insurasafe-oidc-url', value: 'https://${publicApiHost}/.well-known/openid-configuration' }
}

resource logger 'Microsoft.ApiManagement/service/loggers@2023-09-01-preview' = {
  parent: apim
  name: 'appi'
  properties: { loggerType: 'applicationInsights', resourceId: appInsightsId, credentials: { connectionString: appInsightsConnectionString } }
}

resource api 'Microsoft.ApiManagement/service/apis@2023-09-01-preview' = {
  parent: apim
  name: 'insurasafe-v1'
  properties: {
    displayName: 'InsuraSafe API v1'
    path: ''
    protocols: ['https']
    serviceUrl: 'https://${publicApiHost}'
    subscriptionRequired: false
    // Operations are imported by infrastructure/scripts/deploy.sh:
    //   az apim api import --path '' --api-id insurasafe-v1 --specification-format OpenApi --specification-path docs/api/openapi/public-api.yaml
    // (the merged spec exceeds Bicep's 128 KB loadTextContent limit)
  }
}

resource policy 'Microsoft.ApiManagement/service/apis/policies@2023-09-01-preview' = {
  parent: api
  name: 'policy'
  properties: { format: 'rawxml', value: loadTextContent('../../../terraform/apim-policies/api-policy.xml') }
  dependsOn: [oidc]
}

resource partners 'Microsoft.ApiManagement/service/products@2023-09-01-preview' = {
  parent: apim
  name: 'insurasafe-partners'
  properties: { displayName: 'InsuraSafe Partner API', subscriptionRequired: true, approvalRequired: true, subscriptionsLimit: 5, state: 'published' }
}

resource partnerApi 'Microsoft.ApiManagement/service/products/apis@2023-09-01-preview' = {
  parent: partners
  name: api.name
}

resource partnerPolicy 'Microsoft.ApiManagement/service/products/policies@2023-09-01-preview' = {
  parent: partners
  name: 'policy'
  properties: { format: 'rawxml', value: loadTextContent('../../../terraform/apim-policies/partner-product-policy.xml') }
}

resource diag 'Microsoft.ApiManagement/service/apis/diagnostics@2023-09-01-preview' = {
  parent: api
  name: 'applicationinsights'
  properties: {
    loggerId: logger.id
    alwaysLog: 'allErrors'
    logClientIp: false
    httpCorrelationProtocol: 'W3C'
    sampling: { samplingType: 'fixed', percentage: env == 'prod' ? 20 : 100 }
  }
}

output gatewayUrl string = apim.properties.gatewayUrl
output name string = apim.name
